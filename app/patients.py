"""Synthetic patient views derived from committed records only."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from .auth import admin, analyst, authorize
from .models import Activity, LabRecord as Lab, PatientProfile as Profile, Review


def reader(current=Depends(analyst)):
    return authorize(current, {"analyst", "admin"})


def utc(value):
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


class Details(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: str = Field(min_length=1)
    alias: str = Field(max_length=80)
    birth_year: int | None = Field(ge=1900, strict=True)
    version: int = Field(ge=0)


def register(api, get_db):
    @api.get("/patients", dependencies=[Depends(reader)])
    def directory(response: Response, search: str = "", status: Literal["all", "invalid", "valid"] = "all",
                  limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                  db: Session = Depends(get_db)):
        linked = func.trim(Lab.patient_id) != ""
        missing = db.scalar(select(func.count(Lab.id)).where(~linked))
        detached = db.scalar(select(func.count(Profile.id)).where(
            ~select(Lab.id).where(Lab.patient_id == Profile.patient_id).exists()))
        invalid = func.sum(case((Lab.status == "invalid", 1), else_=0))
        groups = select(Lab.patient_id, func.count().label("total"), invalid.label("invalid"),
                        func.min(Lab.imported_at).label("first"), func.max(Lab.imported_at).label("last")
                        ).where(linked).group_by(Lab.patient_id)
        if status != "all":
            groups = groups.having(invalid > 0 if status == "invalid" else invalid == 0)
        g = groups.subquery()
        stmt = select(g, Profile.alias, Profile.birth_year, Profile.version).outerjoin(
            Profile, Profile.patient_id == g.c.patient_id)
        if search.strip():
            stmt = stmt.where(or_(*(f.icontains(search.strip(), autoescape=True)
                                    for f in (g.c.patient_id, Profile.alias))))
        response.headers["X-Total-Count"] = str(db.scalar(select(func.count()).select_from(stmt.subquery())))
        rows = db.execute(stmt.order_by(g.c.last.desc(), g.c.patient_id).offset(offset).limit(limit))
        return {"missing": missing, "detached": detached, "patients": [
            dict(r._mapping, first=utc(r.first), last=utc(r.last), version=r.version or 0,
                 alias=r.alias or "") for r in rows]}

    @api.put("/patients/profile", dependencies=[Depends(admin)])
    def save(data: Details, db: Session = Depends(get_db)):
        if (not data.patient_id.strip() or "\x00" in data.patient_id + data.alias
                or (data.birth_year and data.birth_year > datetime.now(timezone.utc).year)):
            raise HTTPException(422, "Check the patient ID, alias and birth year.")
        if not db.scalar(select(Lab.id).where(Lab.patient_id == data.patient_id).limit(1)):
            raise HTTPException(404, "No linked records.")
        profile = db.scalar(select(Profile).where(Profile.patient_id == data.patient_id))
        if (profile.version if profile else 0) != data.version:
            raise HTTPException(409, "Profile changed. Refresh and retry.")
        if profile is None:
            profile = Profile(patient_id=data.patient_id)
            db.add(profile)
        profile.alias, profile.birth_year = data.alias.strip(), data.birth_year
        try:
            db.flush()
            db.add(Activity(action="profile", channel="api", outcome="success",
                            filename=f"Profile {profile.id} v{profile.version}"))
            db.commit()
        except (IntegrityError, StaleDataError):
            db.rollback()
            raise HTTPException(409, "Profile changed. Refresh and retry.") from None
        return {"version": profile.version}

    @api.get("/patients/history", dependencies=[Depends(reader)])
    def history(patient_id: str, limit: int = Query(25, ge=1, le=100),
                offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
        if not patient_id.strip():
            raise HTTPException(422, "Missing patient ID.")
        match = Lab.patient_id == patient_id
        total = db.scalar(select(func.count(Lab.id)).where(match))
        if not total:
            raise HTTPException(404, "No linked records.")
        newest = (Lab.imported_at.desc(), Lab.id.desc())
        rows = db.scalars(select(Lab).where(match).options(selectinload(Lab.issues))
                          .order_by(*newest).offset(offset).limit(limit)).all()
        approvals = dict(db.execute(select(Review.record_id, Review.created_at).where(
            Review.record_id.in_([r.id for r in rows]), Review.stage == "Approved")).all())
        points = db.execute(select(Lab.test_code, Lab.unit, Lab.result_raw, Lab.imported_at)
                            .where(match, Lab.status == "valid").order_by(*newest).limit(501)).all()
        return {"total": total, "truncated": len(points) > 500,
                "points": [dict(test=t.upper(), unit=u, result=v, time=utc(d))
                           for t, u, v, d in reversed(points[:500])],
                "rows": [dict(id=r.id, source=r.source_id, test=r.test_code, unit=r.unit,
                              result=r.result_raw, status=r.status, time=utc(r.imported_at),
                              effective=(r.fhir_meta or {}).get("effectiveDateTime"),
                              approved=utc(approvals[r.id]) if r.id in approvals else None,
                              issues=[i.message for i in r.issues]) for r in rows]}
