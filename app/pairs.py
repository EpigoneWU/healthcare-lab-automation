"""Compare matching records without changing either observation."""
from datetime import timezone
from typing import Literal

from fastapi import Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .assistant import Confirmation, log
from .models import LabRecord as Lab, PairDecision, ValidationIssue
from .patients import reader


class Decision(Confirmation):
    verdict: Literal["duplicate", "repeat", "uncertain"]
    version: int = Field(ge=0, strict=True)
    statuses: tuple[str, str]


def peers(row):
    if row is None or any(issue.code == "MISSING_FIELD" for issue in row.issues):
        raise HTTPException(404, "No complete record found.")
    return select(Lab).where(
        Lab.id != row.id, Lab.patient_id == row.patient_id, Lab.test_code == row.test_code,
        Lab.result_raw == row.result_raw, Lab.unit == row.unit,
        ~Lab.issues.any(ValidationIssue.code == "MISSING_FIELD"))


def history(a, b):
    left, right = sorted((a, b))
    return select(PairDecision).where(
        PairDecision.left_id == left, PairDecision.right_id == right
    ).order_by(PairDecision.version.desc())


def display(row):
    meta = row.fhir_meta or {}
    return dict(id=row.id, source=row.source_id, patient=row.patient_id, test=row.test_code,
                result=row.result_raw, unit=row.unit, status=row.status, loinc=meta.get("loinc"),
                observed=meta.get("effectiveDateTime"), imported=row.imported_at.replace(tzinfo=timezone.utc))


def register(api, get_db):
    @api.get("/assistant/{record_id}/matches", dependencies=[Depends(reader)])
    def compare(record_id: int, offset: int = Query(0, ge=0, le=2147483647),
                db: Session = Depends(get_db)):
        row = db.get(Lab, record_id)
        stmt = peers(row)
        other = db.scalar(stmt.order_by(Lab.id).offset(offset).limit(1))
        if other is None:
            raise HTTPException(404, "Match unavailable. Refresh the findings.")
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        decisions = db.scalars(history(row.id, other.id).limit(10))
        return dict(total=total, rows=[display(row), display(other)], history=[
            dict(version=d.version, actor=d.actor, verdict=d.verdict, reason=d.reason,
                 time=d.created_at.replace(tzinfo=timezone.utc)) for d in decisions])

    @api.post("/assistant/{record_id}/matches/{peer_id}")
    def decide(record_id: int, peer_id: int, body: Decision, db: Session = Depends(get_db),
               current=Depends(reader)):
        if not body.confirmed:
            raise HTTPException(422, "Confirm the decision first.")
        left, right = sorted((record_id, peer_id))
        rows = db.scalars(select(Lab).where(Lab.id.in_([left, right])).order_by(Lab.id)
                          .with_for_update()).all()
        if len(rows) != 2 or db.scalar(peers(rows[0]).where(Lab.id == right)) is None:
            raise HTTPException(409, "Records must form a current matching pair.")
        latest = db.scalar(history(left, right).limit(1))
        statuses = {row.id: row.status for row in rows}
        if body.version != (latest.version if latest else 0) or body.statuses != (
                statuses[record_id], statuses[peer_id]):
            raise HTTPException(409, "Comparison changed. Reload before deciding.")
        version = body.version + 1
        db.add(PairDecision(left_id=left, right_id=right, version=version, actor=current.name,
                            verdict=body.verdict, reason=body.reason))
        db.add(log("pair_decision", f"Records {left}/{right} v{version} · {body.verdict}"))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Decision changed. Refresh the comparison.") from None
        return {"version": version, "verdict": body.verdict}
