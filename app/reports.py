"""Versioned aggregate snapshots. User-supplied identifiers never enter exports."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal, get_args

from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from .auth import admin
from .models import Activity, CancerCase, LabRecord, Report, Schedule
from .patients import reader, utc
from .registry import Category, metrics, outcome, today

Period = Literal["Monthly", "Quarterly", "Annual"]
MONTHS = {"Monthly": 1, "Quarterly": 3, "Annual": 12}


class RequestRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: Literal["Monthly", "Quarterly", "Annual", "Custom"]
    start: date
    end: date | None = None


class Setting(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    version: int = Field(ge=0)


def bounds(period, day):
    width = MONTHS[period]
    month = (day.month - 1) // width * width + 1
    start = date(day.year, month, 1)
    following = date(day.year + (month + width > 12), (month + width - 1) % 12 + 1, 1)
    return start, following


def snapshot(db, start, end):
    lower = datetime.combine(start, time.min, timezone.utc)
    upper = datetime.combine(end + timedelta(days=1), time.min, timezone.utc)
    counts = dict(db.execute(select(LabRecord.status, func.count()).where(
        LabRecord.imported_at >= lower, LabRecord.imported_at < upper).group_by(LabRecord.status)).all())
    cases = db.scalars(select(CancerCase).where(CancerCase.diagnosed.between(start, end)))
    rows = [outcome(case, end.isoformat()) for case in cases]
    return dict(schema=1, valid=counts.get("valid", 0), invalid=counts.get("invalid", 0),
                total=metrics(rows),
                groups={name: metrics([r for r in rows if r["category"] == name])
                        for name in get_args(Category)})


def generate(db, period, start, end, actor, key=None):
    report = Report(period=period, start=start, end=end, actor=actor, scheduled_key=key,
                    snapshot=snapshot(db, start, end))
    db.add(report)
    db.flush()
    db.add(Activity(action="report", channel="worker" if key else "api", actor=actor,
                    outcome="success", filename=f"{period} report #{report.id}"))
    return report


def run_due(db, day):
    """Catch up at most twelve missed periods per schedule per worker cycle."""
    for schedule in db.scalars(select(Schedule).where(Schedule.next_run <= day)).all():
        for _ in range(12):
            due = schedule.next_run
            if due > day:
                break
            end = due - timedelta(days=1)
            start, _ = bounds(schedule.period, end)
            key = f"{schedule.period}-{start}"
            if not db.scalar(select(Report.id).where(Report.scheduled_key == key)):
                generate(db, schedule.period, start, end, "@worker", key)
            schedule.next_run = bounds(schedule.period, due)[1]


def metadata(r):
    return dict(id=r.id, period=r.period, start=r.start, end=r.end, created=utc(r.created_at),
                actor=r.actor, cases=r.snapshot["total"]["cases"],
                records=r.snapshot["valid"] + r.snapshot["invalid"])


def register(api, get_db, page):
    @api.get("/reports", dependencies=[Depends(reader)])
    def history(response: Response, limit: int = Query(10, ge=1, le=100),
                offset: int = Query(0, ge=0), db=Depends(get_db)):
        result = page(select(Report).order_by(Report.id.desc()), db, response, limit, offset)
        settings = {s.period: dict(next_run=s.next_run, version=s.version)
                    for s in db.scalars(select(Schedule))}
        return dict(rows=[metadata(r) for r in result], schedules=settings, today=today())

    @api.post("/reports", status_code=201)
    def create(data: RequestRange, current=Depends(reader), db=Depends(get_db)):
        now = today()
        if data.start.year < 1900 or data.start > now:
            raise HTTPException(422, "Choose a start date from 1900 through today.")
        if data.period == "Custom":
            start, end = data.start, data.end
            if not end or not start <= end <= now:
                raise HTTPException(422, "Choose an inclusive date range ending by today.")
        else:
            start, following = bounds(data.period, data.start)
            end = min(now, following - timedelta(days=1))
        row = generate(db, data.period, start, end, current.name)
        db.commit()
        return metadata(row)

    @api.put("/reports/schedules/{period}", dependencies=[Depends(admin)])
    def configure(period: Period, setting: Setting, db=Depends(get_db)):
        schedule = db.scalar(select(Schedule).where(Schedule.period == period))
        if setting.version != (schedule.version if schedule else 0):
            raise HTTPException(409, "Schedule changed. Refresh first.")
        if schedule is None:
            schedule = Schedule(period=period)
            db.add(schedule)
        if setting.enabled and not schedule.next_run:
            schedule.next_run = bounds(period, today())[1]
        if not setting.enabled:
            schedule.next_run = None
        db.add(Activity(action="schedule", channel="api", filename=period,
                        outcome="enabled" if setting.enabled else "disabled"))
        try:
            db.commit()
        except (IntegrityError, StaleDataError):
            db.rollback()
            raise HTTPException(409, "Schedule changed. Refresh first.") from None
        return {"next_run": schedule.next_run, "version": schedule.version}

    @api.get("/reports/{report_id}/{kind}", dependencies=[Depends(reader)])
    def download(report_id: int, kind: Literal["pdf", "xlsx"], db=Depends(get_db)):
        from .report_files import excel, pdf
        report = db.get(Report, report_id)
        if report is None:
            raise HTTPException(404, "Report not found.")
        filename = f"lab-{report.start}-{report.end}-{report.id}.{kind}"
        payload = pdf(report) if kind == "pdf" else excel(report)
        mime = ("application/pdf" if kind == "pdf" else
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        db.add(Activity(action="export", channel="reports", filename=filename,
                        outcome="success", exported=1))
        db.commit()
        return Response(payload, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})
