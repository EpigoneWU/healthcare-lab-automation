from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from .db import SessionLocal, init_db
from .models import LabRecord, ValidationIssue
import csv
import os
import tempfile
from pathlib import Path

from fastapi import File, UploadFile
from .pipeline import import_csv

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="Healthcare Lab Data Quality API", version="0.1.0", lifespan=lifespan,
              description="Synthetic data only. Data validation, not clinical decision support.")

def get_db():
    with SessionLocal() as session:
        yield session

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/summary")
def summary(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(LabRecord)) or 0
    invalid = db.scalar(select(func.count()).select_from(LabRecord).where(LabRecord.status == "invalid")) or 0
    issues = db.scalar(select(func.count()).select_from(ValidationIssue)) or 0
    return {"total_records": total, "valid_records": total - invalid,
            "invalid_records": invalid, "validation_issues": issues,
            "data_quality_pass_rate": round((total - invalid) / total * 100, 2) if total else None}

@app.get("/api/records")
def records(status: str | None = None, limit: int = Query(100, ge=1, le=500),
            db: Session = Depends(get_db)):
    if status not in (None, "valid", "invalid"):
        raise HTTPException(400, "status must be valid or invalid")
    stmt = select(LabRecord).options(selectinload(LabRecord.issues)).order_by(LabRecord.id).limit(limit)
    if status:
        stmt = stmt.where(LabRecord.status == status)
    return [{"id": x.id, "source_id": x.source_id, "patient_id": x.patient_id,
             "test_code": x.test_code, "result": x.result_raw, "unit": x.unit,
             "status": x.status,
             "issues": [{"code": i.code, "message": i.message} for i in x.issues]}
            for x in db.scalars(stmt).all()]



MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 MB


@app.post("/api/upload")
async def upload_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    filename = file.filename or ""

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

        result = import_csv(temp_path, db)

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
        await file.close()
        if temp_path is not None:
            os.unlink(temp_path)

@app.get("/api/analytics")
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

