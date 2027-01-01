"""Versioned review of failed imports. Only approval changes a lab record."""
from dataclasses import asdict
from datetime import timezone
from typing import Literal

from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import analyst, authorize
from .models import Activity, LabRecord, Review, ValidationIssue
from .validation import validate


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["start", "correct", "validate", "approve"]
    version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=500)
    changes: dict[Literal["patient_id", "test_code", "unit", "source_id", "result"], str] = Field(default_factory=dict)


def initial(record):
    fields = dict(source_id=record.source_id, patient_id=record.patient_id,
                  test_code=record.test_code, unit=record.unit, result=record.result_raw)
    if any(i.message == "Required field missing: source_id" for i in record.issues):
        fields["source_id"] = ""
    return fields


def entry(row):
    return dict(version=row.version, stage=row.stage, actor=row.actor, reason=row.reason,
                fields=row.payload, issues=row.issues, time=row.created_at.replace(tzinfo=timezone.utc))


def quality(db):
    total = db.scalar(select(func.count(LabRecord.id)))
    duplicates = db.scalar(select(func.sum(Activity.skipped_duplicates)).where(
        Activity.action == "import", Activity.outcome == "success")) or 0

    def passed(*codes):
        failed = db.scalar(select(func.count(ValidationIssue.record_id.distinct())).where(
            ValidationIssue.code.in_(codes)))
        return round(100 * (total - failed) / total, 2) if total else None

    valid = db.scalar(select(func.count(LabRecord.id)).where(LabRecord.status == "valid"))
    return {"Completeness": passed("MISSING_FIELD"),
            "Accuracy proxy": passed("INVALID_RESULT"),
            "Consistency": passed("UNIT_MISMATCH", "UNKNOWN_TEST"),
            "Uniqueness": round(100 * total / (total + duplicates), 2) if total else None,
            "Validity": round(100 * valid / total, 2) if total else None}


def transition(db, record, latest, cmd, current):
    stage = latest.stage if latest else "Pending"
    if cmd.version != (latest.version if latest else 0):
        raise HTTPException(409, "A newer version exists. Refresh before editing.")
    allowed = {"start": {"Pending"}, "correct": {"Under review", "Corrected", "Revalidated"},
               "validate": {"Corrected"}, "approve": {"Revalidated"}}
    if record.status != "invalid" or stage not in allowed[cmd.action]:
        raise HTTPException(409, "This action is unavailable at the current stage.")
    if cmd.action != "correct" and cmd.changes:
        raise HTTPException(422, "Only corrections can change fields.")
    original = initial(record)
    fields = dict(latest.payload if latest else original)
    if cmd.action == "correct":
        for key, value in cmd.changes.items():
            if len(value) > 512 or "\x00" in value:
                raise HTTPException(422, "Invalid field length or character.")
            if key == "source_id" and (original[key] or value.startswith("missing-id:")):
                raise HTTPException(422, "Existing and reserved identifiers are protected.")
            if key == "test_code" and record.fhir_meta:
                raise HTTPException(422, "FHIR test codes are fixed by the original coding.")
            fields[key] = value
        if fields == latest.payload:
            raise HTTPException(422, "Change at least one field.")
    issues = [asdict(i) for i in validate(fields)]
    stage = {"start": "Under review", "correct": "Corrected", "validate": "Revalidated",
             "approve": "Approved"}[cmd.action]
    if cmd.action in ("validate", "approve") and issues:
        raise HTTPException(422, "Resolve all issues before continuing.")
    alias = None
    if cmd.action == "approve":
        if not original["source_id"]:
            alias = record.source_id
        for key, value in fields.items():
            setattr(record, "result_raw" if key == "result" else key, value)
        record.status = "valid"
        record.issues.clear()
    db.add(Review(record_id=record.id, version=cmd.version + 1, stage=stage,
                  actor=current.name, reason=cmd.reason, payload=fields, issues=issues,
                  original_key=alias))
    db.add(Activity(action="review", channel="api", filename=f"Record {record.id} v{cmd.version + 1}",
                    outcome=stage))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Version or source ID conflict. Refresh and check the ID.") from None
    return {"stage": stage, "version": cmd.version + 1}


def register(api, get_db, page):
    @api.get("/quality")
    def metrics(db: Session = Depends(get_db)):
        return quality(db)

    @api.get("/reviews", dependencies=[Depends(analyst)])
    def queue(response: Response, record_id: int | None = None, approved: bool = False, limit: int = Query(25, ge=1, le=100),
              offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
        stmt = select(LabRecord).order_by(LabRecord.id)
        if record_id is not None:
            stmt = stmt.where(LabRecord.id == record_id)
        if approved:
            stmt = stmt.where(LabRecord.id.in_(select(Review.record_id).where(Review.stage == "Approved")))
        else:
            stmt = stmt.where(LabRecord.status == "invalid")
        records = page(stmt, db, response, limit, offset)
        history = {r.id: [] for r in records}
        for row in db.scalars(select(Review).where(Review.record_id.in_(history.keys())).order_by(Review.version)):
            history[row.record_id].append(entry(row))
        return [dict(id=r.id, fhir=bool(r.fhir_meta), history=history[r.id],
                     original=history[r.id][0]["fields"] if history[r.id] else initial(r),
                     issues=[i.message for i in r.issues]) for r in records]

    @api.post("/reviews/{record_id}")
    def update(record_id: int, cmd: Command, current=Depends(analyst), db: Session = Depends(get_db)):
        authorize(current, {"admin"} if cmd.action == "approve" else {"analyst", "admin"})
        record = db.get(LabRecord, record_id)
        if not record:
            raise HTTPException(404, "Unknown record.")
        latest = db.scalar(select(Review).where(Review.record_id == record_id)
                           .order_by(Review.version.desc()).limit(1))
        return transition(db, record, latest, cmd, current)
