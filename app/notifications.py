"""Live, aggregate-only in-app alerts. No delivery jobs or outbound calls."""
from datetime import timedelta
from hashlib import sha256

from fastapi import Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Activity, Assignment, LabRecord, PairDecision, Review, utc_now
from .monitor import pair_progress
from .patients import reader


def register(api, get_db):
    @api.get("/notifications")
    def notifications(rate: int = Query(10, ge=1, le=100),
                      rise: int = Query(5, ge=1, le=100),
                      days: int = Query(7, ge=1, le=365),
                      pairs: int = Query(1, ge=1, le=1000000),
                      principal=Depends(reader), db: Session = Depends(get_db)):
        alerts = []

        def add(kind, title, detail, target, *state):
            version = sha256(repr((kind, state)).encode()).hexdigest()
            alerts.append(dict(kind=kind, title=title, detail=detail, target=target, version=version))

        imports = db.scalars(select(Activity).where(
            Activity.action == "import", Activity.outcome == "success", Activity.imported > 0
        ).order_by(Activity.created_at.desc(), Activity.id.desc()).limit(2)).all()
        if imports:
            latest = imports[0]
            current = latest.invalid * 100 / latest.imported
            if latest.invalid * 100 >= rate * latest.imported:
                add("rate", "Import failure threshold reached",
                    f"{latest.invalid} of {latest.imported} new records failed validation "
                    f"({current:.2f}%). Threshold: {rate}%.", "activity", latest.id, rate)
            if len(imports) == 2:
                previous = imports[1]
                delta = latest.invalid * previous.imported - previous.invalid * latest.imported
                if delta * 100 >= rise * latest.imported * previous.imported:
                    add("rise", "Import failure rate increased",
                        f"From {previous.invalid / previous.imported:.2%} to {current:.2f}% "
                        f"across the last two non-empty imports. Threshold: +{rise} pp.",
                        "monitor", latest.id, previous.id, rise)

        started = select(Review.id).where(Review.record_id == LabRecord.id).exists()
        overdue = db.scalars(select(LabRecord.id).where(
            LabRecord.status == "invalid", ~started,
            LabRecord.imported_at <= utc_now() - timedelta(days=days)
        ).order_by(LabRecord.id).execution_options(yield_per=500))
        digest = sha256()
        count = 0
        for count, record_id in enumerate(overdue, 1):
            digest.update(f"{record_id},".encode())
        if count:
            add("review", "Review overdue", f"Records awaiting review for at least {days} days: {count}.",
                "quality", digest.hexdigest(), days)

        stats = pair_progress(db, None, None)
        if stats["pending"] + stats["uncertain"] >= pairs:
            last = db.scalar(select(func.max(PairDecision.id)))
            approved = db.scalar(select(func.max(Review.id)).where(Review.stage == "Approved"))
            add("pairs", "Matching pairs need attention",
                f"Awaiting decision: {stats['pending']}. Under investigation: {stats['uncertain']}. "
                f"Open pair threshold: {pairs}.", "assistant", stats, last, approved, pairs)
        assigned = db.execute(select(Assignment.id, Assignment.version, Assignment.due)
                              .join(LabRecord, LabRecord.id == Assignment.record_id)
                              .where(Assignment.user_id == principal.user_id, LabRecord.status == "invalid")
                              .order_by(Assignment.id)).all()
        if assigned:
            today = utc_now().date()
            past = sum(1 for row in assigned if row.due and row.due < today)
            due = sum(1 for row in assigned if row.due == today)
            add("tasks", "Your review tasks", f"Open: {len(assigned)}. Due today: {due}. Overdue: {past}.",
                "tasks", [(r.id, r.version) for r in assigned], due, past)
        return alerts
