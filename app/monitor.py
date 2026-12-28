"""Aggregate quality metrics for import cohorts and current matching pairs."""
from datetime import date, datetime, time, timezone
from typing import Literal

from fastapi import Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from . import quality_files
from .models import Activity, LabRecord as Lab, PairDecision as Decision, Review, ValidationIssue
from .patients import reader


def bounds(model, start, end):
    if start is None:
        return ()
    return (model.imported_at >= datetime.combine(start, time.min, timezone.utc),
            model.imported_at <= datetime.combine(end, time.max, timezone.utc))


def pair_progress(db, start, end):
    # Count unordered pairs without materialising every combination.
    keys = ("patient_id", "test_code", "result_raw", "unit")
    complete = ~Lab.issues.any(ValidationIssue.code == "MISSING_FIELD")
    sizes = select(func.count().label("n")).select_from(Lab).where(complete, *bounds(Lab, start, end)).group_by(
        *(getattr(Lab, key) for key in keys)).having(func.count() > 1).subquery()
    total = int(db.scalar(select(func.sum(sizes.c.n * (sizes.c.n - 1)))) or 0) // 2

    latest = select(Decision.left_id, Decision.right_id, func.max(Decision.version).label("v")
                    ).group_by(Decision.left_id, Decision.right_id).subquery()
    peer = aliased(Lab)
    stmt = (select(Decision.verdict, func.count()).select_from(Decision)
            .join(latest, (Decision.left_id == latest.c.left_id) &
                  (Decision.right_id == latest.c.right_id) & (Decision.version == latest.c.v))
            .join(Lab, Lab.id == Decision.left_id).join(peer, peer.id == Decision.right_id)
            .where(*bounds(Lab, start, end), *bounds(peer, start, end),
                   complete, ~peer.issues.any(ValidationIssue.code == "MISSING_FIELD"),
                   *(getattr(Lab, key) == getattr(peer, key) for key in keys))
            .group_by(Decision.verdict))
    counts = dict(duplicate=0, repeat=0, uncertain=0)
    counts.update(db.execute(stmt).all())
    return dict(total=total, pending=total - sum(counts.values()), **counts)


def register(api, get_db):
    @api.get("/quality/monitor", dependencies=[Depends(reader)])
    def monitor(period: Literal["day", "month"] = "month", start: date | None = None,
                end: date | None = None, format: Literal["json", "xlsx", "pdf"] = "json",
                db: Session = Depends(get_db)):
        if (start is None) != (end is None) or (start and start > end):
            raise HTTPException(422, "Provide both dates in chronological order.")
        if db.get_bind().dialect.name == "postgresql":
            bucket = func.to_char(func.timezone("UTC", Lab.imported_at),
                                  "YYYY-MM-DD" if period == "day" else "YYYY-MM")
        else:
            bucket = func.substr(Lab.imported_at, 1, 10 if period == "day" else 7)
        started = select(Review.id).where(Review.record_id == Lab.id).exists()
        invalid = Lab.status == "invalid"
        # Only an approved correction can turn a reviewed invalid row valid.
        stmt = select(
            bucket.label("period"), func.count().label("total"),
            func.count().filter(invalid & ~started).label("pending"),
            func.count().filter(invalid & started).label("active"),
            func.count().filter((Lab.status == "valid") & started).label("approved"),
        ).select_from(Lab).where(*bounds(Lab, start, end)).group_by(bucket).order_by(bucket.desc())
        rows = [dict(row) for row in db.execute(stmt).mappings()]
        totals = {key: sum(row[key] for row in rows) for key in ("total", "pending", "active", "approved")}
        pairs = pair_progress(db, start, end)
        scope = f"{start} to {end}" if start else "All imports"
        report = dict(totals=totals, cohorts=rows, pairs=pairs, period=period, scope=scope,
                      summary=quality_files.summary(totals, pairs))
        if format == "json":
            return report
        if format == "pdf":
            payload, mime = quality_files.pdf(report), "application/pdf"
        else:
            payload = quality_files.excel(report)
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"quality-{period}-{scope.lower().replace(' ', '-')}.{format}"
        db.add(Activity(action="export", channel="reports", filename=filename,
                        outcome="success", exported=1))
        db.commit()
        return Response(payload, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})
