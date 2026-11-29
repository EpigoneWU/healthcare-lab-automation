from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from .db import SessionLocal, init_db
from .models import LabRecord, ValidationIssue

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
