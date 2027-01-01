from . import security
from . import integration
from . import reports
from . import registry
from . import patients
from . import reviews
from . import assistant, pairs, monitor, notifications, tasks
from contextlib import asynccontextmanager
from .auth import (configured_token, require_access, router as accounts, signing_key,
                   check_mode, analyst, importer, audit_reader)
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import event
from fastapi import APIRouter, FastAPI, Depends, HTTPException, Query
from sqlalchemy import func, select, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from .db import SessionLocal, init_db
from .models import Activity, LabRecord, ValidationIssue
import csv
import os
import tempfile
from pathlib import Path

from fastapi import File, UploadFile, Response
from datetime import timezone
from io import StringIO
import re
from .fhir import import_fhir, export_fhir
from .pipeline import import_csv, record_failure

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    check_mode()
    yield

app = FastAPI(title="Healthcare Lab Data Quality API", version="0.1.0", lifespan=lifespan,
              description="Synthetic data only. Data validation, not clinical decision support.")

api = APIRouter(prefix="/api", dependencies=[Depends(require_access)])


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Avoid echoing passwords or other submitted input in validation failures.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": err["loc"] if not request.url.path.startswith(("/api/users", "/api/auth")) else ["body"],
         "type": err["type"]} for err in exc.errors()
    ]})


def get_db(request: Request):
    with SessionLocal() as session:
        @event.listens_for(session, "before_flush")
        def attribute_activity(session, context, instances):
            for row in session.new:
                if isinstance(row, Activity):
                    row.actor = getattr(request.state, "actor", None)
        yield session

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(select(LabRecord.id).limit(1))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None
    return {"status": "ready"}


@api.get("/summary")
def summary(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(LabRecord)) or 0
    invalid = db.scalar(select(func.count()).select_from(LabRecord).where(LabRecord.status == "invalid")) or 0
    issues = db.scalar(select(func.count()).select_from(ValidationIssue)) or 0
    return {"total_records": total, "valid_records": total - invalid,
            "invalid_records": invalid, "validation_issues": issues,
            "data_quality_pass_rate": round((total - invalid) / total * 100, 2) if total else None}

def page(stmt, db, response, limit, offset):
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    response.headers["X-Total-Count"] = str(total)
    return db.scalars(stmt.offset(offset).limit(limit)).all()


@api.get("/records")
def records(response: Response, status: str | None = None, limit: int = Query(100, ge=1, le=500),
            offset: int = Query(0, ge=0), search: str = "", db: Session = Depends(get_db)):
    if status not in (None, "valid", "invalid"):
        raise HTTPException(400, "status must be valid or invalid")
    stmt = select(LabRecord).options(selectinload(LabRecord.issues)).order_by(LabRecord.id)
    if status:
        stmt = stmt.where(LabRecord.status == status)
    if search.strip():
        stmt = stmt.where(or_(*(field.icontains(search.strip(), autoescape=True)
                                for field in (LabRecord.source_id, LabRecord.patient_id, LabRecord.test_code))))
    return [{"format": "FHIR" if x.fhir_meta else "CSV", "id": x.id, "source_id": x.source_id, "patient_id": x.patient_id,
             "test_code": x.test_code, "result": x.result_raw, "unit": x.unit,
             "status": x.status,
             "issues": [{"code": i.code, "message": i.message} for i in x.issues]}
            for x in page(stmt, db, response, limit, offset)]



MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 MB


@api.post("/upload", dependencies=[Depends(importer)])
async def upload_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    filename = Path((file.filename or "").replace("\\", "/")).name
    try:
        return await process_upload(file, db, filename)
    except HTTPException as exc:
        record_failure(db, filename, "api", str(exc.detail))
        raise
    finally:
        await file.close()


async def process_upload(file: UploadFile, db: Session, filename: str):

    if Path(filename).suffix.lower() != ".csv":
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed",
        )

    temp_path = None

    try:
        content = await file.read(MAX_UPLOAD_SIZE + 1)

        if len(content) > MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=413,
                detail="CSV file exceeds 5 MB limit",
            )

        if not content:
            raise HTTPException(
                status_code=400,
                detail="Uploaded CSV is empty",
            )

        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=400,
                detail="CSV must use UTF-8 encoding",
            )

        with tempfile.NamedTemporaryFile(
            mode="wb",
            suffix=".csv",
            delete=False,
        ) as temporary_file:
            temporary_file.write(content)
            temp_path = temporary_file.name

        result = import_csv(temp_path, db, upload_name=filename)

        return {
            "message": "CSV processed successfully",
            "filename": filename,
            "imported": result["imported"],
            "invalid": result["invalid"],
            "skipped_duplicates": result["skipped_duplicates"],
        }

    except (ValueError, csv.Error) as exc:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    finally:
        if temp_path is not None:
            os.unlink(temp_path)


@api.post("/fhir/import", dependencies=[Depends(importer)])
async def upload_fhir(file: UploadFile = File(...), db: Session = Depends(get_db)):
    name = Path((file.filename or "").replace("\\", "/")).name
    try:
        if not name.lower().endswith(".json"):
            raise ValueError("Expected a JSON file")
        content = await file.read(MAX_UPLOAD_SIZE + 1)
        if len(content) > MAX_UPLOAD_SIZE:
            raise HTTPException(413, "JSON exceeds 5 MiB")
        result = import_fhir(content, db, name)
        return {"filename": name, "message": "FHIR processed successfully", **result}
    except ValueError as exc:
        record_failure(db, name, "fhir", str(exc))
        raise HTTPException(400, str(exc)) from exc
    except HTTPException as exc:
        record_failure(db, name, "fhir", str(exc.detail))
        raise
    finally:
        await file.close()


@api.get("/fhir/export", dependencies=[Depends(analyst)])
def download_fhir(db: Session = Depends(get_db)):
    name = "observations.json"
    return Response(export_fhir(db, name), media_type="application/fhir+json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"',
                             "Cache-Control": "no-store"})


@api.get("/analytics")
def analytics(db: Session = Depends(get_db)):
    status_rows = db.execute(
        select(
            LabRecord.status,
            func.count(LabRecord.id)
        ).group_by(LabRecord.status)
    ).all()

    issue_rows = db.execute(
        select(
            ValidationIssue.code,
            func.count(ValidationIssue.id)
        ).group_by(ValidationIssue.code)
        .order_by(func.count(ValidationIssue.id).desc())
    ).all()

    test_rows = db.execute(
        select(
            LabRecord.test_code,
            func.count(LabRecord.id)
        ).group_by(LabRecord.test_code)
        .order_by(func.count(LabRecord.id).desc())
    ).all()

    return {
        "status_distribution": [
            {"name": status, "value": count}
            for status, count in status_rows
        ],
        "issue_distribution": [
            {"code": code, "count": count}
            for code, count in issue_rows
        ],
        "test_distribution": [
            {"test_code": code, "count": count}
            for code, count in test_rows
        ],
    }



def activity_page(db, response, limit, offset, *, imports_only=False, worker_only=False):
    stmt = select(Activity).order_by(Activity.id.desc())
    if worker_only:
        stmt = stmt.where(Activity.channel == "worker")
    if imports_only:
        stmt = stmt.where(Activity.action == "import")
    rows = page(stmt, db, response, limit, offset)
    # SQLite drops timezone information on read. All writes use UTC.
    return [{"id": row.id, "created_at": (row.created_at.astimezone(timezone.utc) if row.created_at.tzinfo
                             else row.created_at.replace(tzinfo=timezone.utc)),
             **({"actor": row.actor} if row.actor else {}), "action": row.action, "channel": row.channel, "filename": row.filename,
             "outcome": row.outcome, "imported": row.imported, "invalid": row.invalid,
             "skipped_duplicates": row.skipped_duplicates, "skipped_unsupported": row.skipped_unsupported, "exported": row.exported,
             "error": row.error} for row in rows]


@api.get("/imports", dependencies=[Depends(analyst)])
def imports(response: Response, limit: int = Query(25, ge=1, le=500),
            offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    return activity_page(db, response, limit, offset, imports_only=True)


@api.get("/jobs", tags=["Automation"], dependencies=[Depends(analyst)])
def jobs(response: Response, limit: int = Query(25, ge=1, le=500),
         offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    """Scheduled imports, quality alerts, email delivery and backup results."""
    return activity_page(db, response, limit, offset, worker_only=True)


@api.get("/audit", dependencies=[Depends(audit_reader)])
def audit(response: Response, limit: int = Query(25, ge=1, le=500),
          offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    return activity_page(db, response, limit, offset)


def csv_cell(value: str):
    # Neutralize spreadsheet formulas in user-controlled columns.
    if re.fullmatch(r"[+-][0-9]+(?:\.[0-9]+)?", value):
        return value
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


@api.get("/records/invalid.csv", dependencies=[Depends(analyst)])
def export_invalid(db: Session = Depends(get_db)):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["source_id", "patient_id", "test_code", "result", "unit", "issues"])
    stmt = (select(LabRecord).where(LabRecord.status == "invalid")
            .options(selectinload(LabRecord.issues)).order_by(LabRecord.id)
            .execution_options(yield_per=500))
    count = 0
    for row in db.scalars(stmt):
        issues = " | ".join(f"{i.code}: {i.message}" for i in row.issues)
        writer.writerow(map(csv_cell, [row.source_id, row.patient_id, row.test_code,
                                       row.result_raw, row.unit, issues]))
        count += 1
    filename = "invalid-records.csv"
    db.add(Activity(action="export", channel="api", filename=filename,
                    outcome="success", exported=count))
    db.commit()
    return Response(output.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    })



@api.get("/session")
def session_status(current=Depends(require_access)):
    if current.user_id:
        return {"authenticated": True, "username": current.name, "role": current.role}
    return {"authenticated": configured_token() is not None}


@app.get("/api/auth/mode", tags=["Accounts"])
def mode():
    return {"accounts": signing_key() is not None}


integration.register(api, get_db, page, MAX_UPLOAD_SIZE)
registry.register(api, get_db, page)
reports.register(api, get_db, page)
patients.register(api, get_db)
reviews.register(api, get_db, page)
assistant.register(api, get_db)
pairs.register(api, get_db)
monitor.register(api, get_db)
notifications.register(api, get_db)
tasks.register(api, get_db)
app.include_router(security.router)
app.include_router(accounts)
app.include_router(api)
