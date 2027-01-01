"""Review status remains authoritative. Assignment never grants review privileges."""
from datetime import date
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from .models import Activity, Assignment, LabRecord, Review, User, utc_now
from .patients import reader


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0, strict=True)
    owner: str | None = Field(max_length=48)
    priority: Literal["High", "Normal", "Low"]
    due: date | None


def register(api, get_db):
    @api.get("/tasks")
    def board(mine: bool = False, current=Depends(reader), db: Session = Depends(get_db)):
        latest = select(Review.record_id, func.max(Review.version).label("v"),
                        func.min(Review.created_at).label("started")).group_by(Review.record_id).subquery()
        stmt = (select(LabRecord.id, LabRecord.source_id, Assignment, User.username,
                       Review.stage, Review.created_at, latest.c.started)
                .outerjoin(Assignment, Assignment.record_id == LabRecord.id)
                .outerjoin(User, User.id == Assignment.user_id)
                .outerjoin(latest, latest.c.record_id == LabRecord.id)
                .outerjoin(Review, (Review.record_id == LabRecord.id) & (Review.version == latest.c.v))
                .where((LabRecord.status == "invalid") | (Review.stage == "Approved")))
        if mine:
            stmt = stmt.where(Assignment.user_id == current.user_id)
        today = utc_now().date()
        rows, hours = [], []
        for rid, source, plan, owner, stage, updated, started in db.execute(stmt):
            due = plan.due if plan else None
            done = stage == "Approved"
            if done:
                hours.append((updated - started).total_seconds() / 3600)
            rows.append(dict(id=rid, source=source, stage=stage or "Pending", owner=owner,
                             version=plan.version if plan else 0, priority=plan.priority if plan else "Normal",
                             due=due, overdue=bool(due and due < today and not done)))
        rows.sort(key=lambda r: (not r["overdue"], ("High", "Normal", "Low").index(r["priority"]),
                                 r["due"] or date.max, r["id"]))
        users = []
        if current.role == "admin":
            users = db.scalars(select(User.username).where(User.active, User.role.in_(("admin", "analyst")))
                               .order_by(User.username)).all()
        return dict(rows=rows, users=users, completed=len(hours),
                    average_hours=round(sum(hours) / len(hours), 2) if hours else None)

    @api.put("/tasks/{record_id}")
    def assign(record_id: int, body: Plan, current=Depends(reader), db: Session = Depends(get_db)):
        record = db.get(LabRecord, record_id, with_for_update=True)
        if not record or record.status != "invalid":
            raise HTTPException(409, "Only open reviews can be assigned.")
        plan = db.scalar(select(Assignment).where(Assignment.record_id == record_id))
        if body.version != (plan.version if plan else 0):
            raise HTTPException(409, "Assignment changed. Refresh the board.")
        if current.role != "admin" and (body.owner != current.name or
                                        (plan and plan.user_id not in (None, current.user_id))):
            raise HTTPException(403, "Analysts can only claim unassigned work or edit their own tasks.")
        user_id = None
        if body.owner is not None:
            user_id = db.scalar(select(User.id).where(User.username == body.owner, User.active,
                                                      User.role.in_(("admin", "analyst"))))
            if user_id is None:
                raise HTTPException(422, "Select an active analyst or administrator.")
        if plan is None:
            plan = Assignment(record_id=record_id)
            db.add(plan)
        plan.user_id, plan.priority, plan.due = user_id, body.priority, body.due
        db.add(Activity(action="assignment", channel="tasks", outcome="success",
                        filename=f"#{record_id} · {body.owner or 'Unassigned'} · {body.priority} · {body.due or 'No deadline'}"))
        try:
            db.commit()
        except (IntegrityError, StaleDataError):
            db.rollback()
            raise HTTPException(409, "Assignment changed. Refresh the board.") from None
        return {"version": plan.version}
