"""Synthetic registry workflow. No clinical inference or recommended intervals."""
import csv
from datetime import date, datetime, timezone
from io import StringIO
from typing import Literal, get_args

from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from .models import Activity, CancerCase, LabRecord, utc_now
from .patients import reader

Category = Literal["Breast", "Lung", "Colorectal", "Prostate", "Liver", "Stomach",
                   "Pancreatic", "Cervical", "Ovarian", "Oral", "Thyroid"]
Stage = Literal["Unknown", "Not applicable", "0", "I", "II", "III", "IV"]
Treatment = Literal["Surgery", "Radiotherapy", "Systemic therapy", "Other"]
Action = Literal["Stage updated", "Treatment started", "Completed", "Transferred",
                 "Discontinued", "Follow-up scheduled", "Follow-up attended"]
START, END = "Treatment started", {"Completed", "Transferred", "Discontinued"}


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: str = Field(min_length=1)
    category: Category
    diagnosed: date
    stage: Stage


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    action: Action
    day: date
    stage: Stage | None = None
    treatment: Treatment | None = None
    due: date | None = None


def today():
    return datetime.now(timezone.utc).date()


def state(events):
    status, due, attended, stage = "Not started", None, False, None
    for event in events:
        action = event["action"]
        if event.get("stage"):
            stage = event["stage"]
        if action == START:
            status = "Active"
        elif action in END:
            status = action
        elif event.get("due"):
            due = event["due"]
            attended = False
        elif action == "Follow-up attended":
            attended = True
    return dict(status=status, due=due, attended=attended, stage=stage)


def available(info):
    actions = ["Stage updated"]
    if info["status"] == "Not started":
        actions.append(START)
    elif info["status"] == "Active":
        actions.extend(sorted(END))
    actions.append("Follow-up scheduled" if not info["due"] or info["attended"] else "Follow-up attended")
    return actions


def save(db, case, current, fields):
    case.events = [*case.events, dict(fields, actor=current.name, recorded=utc_now().isoformat())]
    db.add(case)
    try:
        db.flush()
        db.add(Activity(action="registry", channel="api", outcome="success",
                        filename=f"Case {case.id} v{case.version} · {fields['action']}"))
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        raise HTTPException(409, "Duplicate case or concurrent edit. Refresh and check the history.") from None
    return {"id": case.id, "version": case.version}


def outcome(case, cutoff):
    events = [e for e in case.events if e["day"] <= cutoff]
    visits = []
    for event in events:
        if event.get("due"):
            visits.append([event["due"], False])
        elif event["action"] == "Follow-up attended":
            visits[-1][1] = True
    info = state(events)
    return dict(category=case.category, status=info["status"], stage=info["stage"],
                visits=[done for due, done in visits if due <= cutoff])


def metrics(rows):
    started = [r["status"] for r in rows if r["status"] != "Not started"]
    due = [done for r in rows for done in r["visits"]]

    def rate(n, d):
        return {"n": n, "d": d, "percent": round(100 * n / d, 2) if d else None}

    return dict(cases=len(rows), completion=rate(started.count("Completed"), len(started)),
                retention=rate(sum(s in ("Active", "Completed") for s in started), len(started)),
                followup=rate(sum(due), len(due)))


def cohort(db, year):
    cutoff = min(today(), date(year, 12, 31)).isoformat()
    cases = db.scalars(select(CancerCase).where(CancerCase.diagnosed.between(
        date(year, 1, 1), date(year, 12, 31))))
    rows = [outcome(c, cutoff) for c in cases]
    groups = {k: metrics([r for r in rows if r["category"] == k]) for k in get_args(Category)}
    return dict(year=year, cutoff=cutoff, groups=groups, total=metrics(rows))


def register(api, get_db, page):
    @api.get("/registry/insights", dependencies=[Depends(reader)])
    def insights(db=Depends(get_db)):
        """Aggregate by diagnosis month and status at the annual report cutoff."""
        as_of = today()
        groups = {}
        for case in db.scalars(select(CancerCase).execution_options(yield_per=500)):
            year, month = case.diagnosed.year, case.diagnosed.month
            row = outcome(case, min(as_of, date(year, 12, 31)).isoformat())
            key = year, month, row["category"], row["stage"], row["status"]
            group = groups.setdefault(key, dict(year=year, month=month, category=row["category"],
                                                stage=row["stage"], status=row["status"],
                                                cases=0, due=0, attended=0))
            group["cases"] += 1
            group["due"] += len(row["visits"])
            group["attended"] += sum(row["visits"])
        return dict(as_of=as_of, groups=[groups[key] for key in sorted(groups)])

    @api.get("/registry", dependencies=[Depends(reader)])
    def registry(response: Response, patient: str = "", category: Category | None = None,
                 limit: int = Query(10, ge=1, le=100), offset: int = Query(0, ge=0), db=Depends(get_db)):
        stmt = select(CancerCase).order_by(CancerCase.diagnosed.desc(), CancerCase.id.desc())
        if patient.strip():
            stmt = stmt.where(CancerCase.patient_id.icontains(patient.strip(), autoescape=True))
        if category:
            stmt = stmt.where(CancerCase.category == category)
        cases = page(stmt, db, response, limit, offset)
        linked = set(db.scalars(select(LabRecord.patient_id).where(
            LabRecord.patient_id.in_([c.patient_id for c in cases])).distinct()))
        rows = []
        for c in cases:
            info = state(c.events)
            rows.append(dict(id=c.id, patient_id=c.patient_id, category=c.category, diagnosed=c.diagnosed,
                             version=c.version, events=c.events, linked=c.patient_id in linked,
                             actions=available(info), **info))
        return dict(rows=rows, categories=get_args(Category), stages=get_args(Stage),
                    treatments=get_args(Treatment), today=today())

    @api.post("/registry", status_code=201)
    def create(data: Registration, current=Depends(reader), db=Depends(get_db)):
        if data.diagnosed.year < 1900 or data.diagnosed > today() or not data.patient_id.strip() or "\x00" in data.patient_id:
            raise HTTPException(422, "Check the diagnosis date and patient ID.")
        if not db.scalar(select(LabRecord.id).where(LabRecord.patient_id == data.patient_id).limit(1)):
            raise HTTPException(404, "Use an existing synthetic patient ID.")
        case = CancerCase(**data.model_dump(exclude={"stage"}), events=[])
        return save(db, case, current, dict(action="Registered", day=data.diagnosed.isoformat(), stage=data.stage))

    @api.post("/registry/{case_id}/events")
    def append(case_id: int, event: Event, current=Depends(reader), db=Depends(get_db)):
        case = db.get(CancerCase, case_id)
        if not case:
            raise HTTPException(404, "Unknown case.")
        if case.version != event.version:
            raise HTTPException(409, "Case changed. Refresh before editing.")
        info = state(case.events)
        if event.action not in available(info):
            raise HTTPException(409, "Action unavailable at this stage.")
        if not case.events[-1]["day"] <= event.day.isoformat() <= today().isoformat():
            raise HTTPException(422, "Event dates must be chronological and not in the future.")
        if ((event.action == "Stage updated") != bool(event.stage)
                or (event.action == START) != bool(event.treatment)
                or (event.action == "Follow-up scheduled") != bool(event.due)
                or (event.due and event.due < event.day)):
            raise HTTPException(422, "Check the fields and follow-up date for this action.")
        return save(db, case, current, event.model_dump(mode="json", exclude_none=True, exclude={"version"}))

    @api.get("/registry/annual", dependencies=[Depends(reader)])
    def annual(year: int = Query(ge=1900, le=9999), download: bool = False, db=Depends(get_db)):
        if year > today().year:
            raise HTTPException(422, "Select a current or past year.")
        report = cohort(db, year)
        if not download:
            return report
        stream = StringIO()
        writer = csv.writer(stream)
        names = ("completion", "retention", "followup")
        writer.writerow(["Diagnosis year", "Through", "Category", "Cases"] +
                        [f"{k} {s}" for k in names for s in ("numerator", "denominator", "percent")])
        for name, values in {**report["groups"], "Total": report["total"]}.items():
            writer.writerow([year, report["cutoff"], name, values["cases"]] +
                            [values[k][s] for k in names for s in ("n", "d", "percent")])
        filename = f"registry-{year}.csv"
        db.add(Activity(action="export", channel="registry", filename=filename, outcome="success",
                        exported=report["total"]["cases"]))
        db.commit()
        return Response(stream.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
