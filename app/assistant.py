"""Local quality checks over committed rows. No model or external I/O."""
from typing import Literal

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .models import Activity, LabRecord as Lab, Review, ValidationIssue
from .patients import reader
from .reviews import Command, transition

Intent = Literal["summary", "missing", "duplicates", "results", "units", "codes"]
RULES = {
    "missing": ("MISSING_FIELD", "Recover the missing field from the original file. Do not infer it."),
    "results": ("INVALID_RESULT", "Verify the number and decimal separator against the source."),
    "units": ("UNIT_MISMATCH", "Verify the source unit and value together before correcting either."),
    "codes": ("UNKNOWN_TEST", "Check the source mapping against the supported test codes."),
}


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Intent


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    confirmed: StrictBool
    reason: str = Field(min_length=1, max_length=500, pattern=r"^[^\x00]+$")


def log(action, label):
    return Activity(action=action, channel="rules", filename=label, outcome="success")


def analyse(db, intent, offset):
    keys = (Lab.patient_id, Lab.test_code, Lab.result_raw, Lab.unit)
    complete = ~Lab.issues.any(ValidationIssue.code == "MISSING_FIELD")
    repeated = complete & (func.count().over(partition_by=keys) > 1)
    flags = select(
        Lab.id, (Lab.status == "invalid").label("invalid"), repeated.label("duplicates"),
        *(Lab.issues.any(ValidationIssue.code == code).label(name)
          for name, (code, _) in RULES.items()),
    ).subquery()
    cols = flags.c
    affected = cols.invalid | cols.duplicates
    metrics = {"summary": affected, "invalid": cols.invalid, "duplicates": cols.duplicates,
               **{name: cols[name] for name in RULES}}
    counts = dict(db.execute(select(func.count().label("total"), *(
        func.count().filter(condition).label(name) for name, condition in metrics.items()
    )).select_from(flags)).mappings().one())
    skipped = db.scalar(select(func.sum(Activity.skipped_duplicates)).where(
        Activity.action == "import", Activity.outcome == "success")) or 0
    started = select(Review.id).where(Review.record_id == Lab.id).exists()
    stmt = (select(Lab, cols.duplicates, started).join(flags, Lab.id == cols.id)
            .options(selectinload(Lab.issues)).where(metrics[intent])
            .order_by(Lab.id).offset(offset).limit(10))
    items = []
    for record, duplicate, reviewed in db.execute(stmt):
        advice = [tip for code, tip in RULES.values() if any(i.code == code for i in record.issues)]
        reasons = [i.message for i in record.issues]
        if duplicate:
            reasons.append("Same patient, test, raw result and unit under different source IDs.")
            advice.append("Compare collection times and source IDs. Repeat tests can be legitimate.")
        items.append(dict(id=record.id, source=record.source_id, duplicate=duplicate, reasons=reasons, advice=advice,
                          pending=record.status == "invalid" and not reviewed))
    return dict(counts=counts, skipped=skipped, items=items)


def register(api, get_db):
    @api.get("/assistant", dependencies=[Depends(reader)])
    def summary(intent: Intent = "summary", offset: int = Query(0, ge=0, le=2147483647),
                db: Session = Depends(get_db)):
        return analyse(db, intent, offset)

    @api.post("/assistant/query", dependencies=[Depends(reader)])
    def query(body: Question, db: Session = Depends(get_db)):
        result = analyse(db, body.intent, 0)
        db.add(log("assist_query", body.intent))
        db.commit()
        return result

    @api.post("/assistant/{record_id}/review")
    def confirm(record_id: int, body: Confirmation, current=Depends(reader), db: Session = Depends(get_db)):
        if not body.confirmed:
            raise HTTPException(422, "Confirm the review first.")
        record = db.get(Lab, record_id)
        if record is None:
            raise HTTPException(404, "Record not found.")
        latest = db.scalar(select(Review).where(Review.record_id == record_id)
                           .order_by(Review.version.desc()).limit(1))
        db.add(log("assist_confirm", f"Record {record_id}"))
        return transition(db, record, latest, Command(action="start", version=0, reason=body.reason), current)
