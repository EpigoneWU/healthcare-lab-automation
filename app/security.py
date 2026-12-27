"""Named account self-service and administrative security reporting."""
import csv
from io import StringIO
from time import time
from typing import Literal

from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
import pyotp
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import db, factors
from .auth import (Credentials, TTL, admin, event, hasher, lock_accounts, require_access,
                   signing_key, throttle, unauthorized)
from .models import AccountSecurity, Activity, LoginSession, User
from .patients import utc

router = APIRouter(prefix="/api/auth", tags=["Account security"])


def named(current=Depends(require_access)):
    if not current.user_id:
        raise HTTPException(403, "Named account required")
    return current


def owner(session, current):
    lock_accounts(session)
    user = session.get(User, current.user_id)
    if not user or not user.active or user.version != current.version:
        raise unauthorized()
    return user


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(min_length=15, max_length=128)
    code: SecretStr = Field(default=SecretStr(""), max_length=64)
    ticket: SecretStr = Field(default=SecretStr(""), max_length=4096)


class Reset(Credentials):
    recovery: SecretStr = Field(min_length=1, max_length=64)
    code: SecretStr = Field(default=SecretStr(""), max_length=6)


@router.get("/security")
def security(response: Response, current=Depends(named)):
    response.headers["Cache-Control"] = "no-store"
    with Session(db.engine) as session:
        row = session.scalar(select(AccountSecurity).where(AccountSecurity.user_id == current.user_id))
        devices = session.scalars(select(LoginSession).where(
            LoginSession.user_id == current.user_id, LoginSession.version == current.version,
            LoginSession.expires > int(time())).order_by(LoginSession.id.desc()))
        return dict(enabled=bool(row and row.factor), remaining=len(row.recovery) if row else 0,
                    sessions=[dict(id=d.id, device=d.device, current=d.id == current.session_id,
                                   started=d.expires - TTL, expires=d.expires) for d in devices])


@router.delete("/sessions/{device_id}")
def revoke(device_id: int, current=Depends(named)):
    with Session(db.engine) as session, session.begin():
        owner(session, current)
        row = session.get(LoginSession, device_id)
        if not row or row.user_id != current.user_id or row.version != current.version:
            raise HTTPException(404, "Unknown session")
        session.delete(row)
        session.add(event(current.name, "revoke", "Single session"))
    return {"signed_out": current.session_id == device_id}


def reject(session, user, row, now):
    if user and user.active and not factors.locked(row, now):
        factors.failure(row, now)
        if row.locked_until:
            session.add(event(user.username, "lock", "Login paused", "Too many attempts"))
    session.add(event(user.username if user else "@anonymous", "challenge", "Account security", "Verification failed"))
    session.commit()
    raise HTTPException(403, "Verification failed or temporarily locked.")


@router.post("/mfa/{action}")
def change(action: Literal["setup", "confirm", "disable", "codes"], data: Proof,
           response: Response, current=Depends(named)):
    response.headers["Cache-Control"] = "no-store"
    throttle("security:" + current.name)
    with Session(db.engine) as session:
        user = owner(session, current)
        row = factors.settings(session, user.id)
        now = int(time())
        if factors.locked(row, now):
            raise HTTPException(403, "Temporarily locked.")
        try:
            hasher.verify(user.password_hash, data.password.get_secret_value())
        except VerificationError:
            reject(session, user, row, now)
        supplied = data.code.get_secret_value().strip()
        if action in ("setup", "confirm") and row.factor:
            raise HTTPException(409, "Already enabled.")
        if action == "setup":
            secret = pyotp.random_base32()
            codes = factors.codes()
            ticket = factors.seal(dict(purpose="setup", uid=user.id, version=user.version,
                                       session=current.session_id, secret=secret,
                                       hashes=[factors.digest(c) for c in codes]))
            session.add(event(current.name, "mfa_setup", "Pending verification"))
            session.commit()
            return dict(secret=secret, codes=codes, ticket=ticket)
        if action == "confirm":
            pending = factors.unseal(data.ticket.get_secret_value(), 600)
            if (pending.get("purpose") != "setup" or pending["uid"] != user.id
                    or pending["version"] != user.version or pending["session"] != current.session_id
                    or not factors.use_otp(row, supplied, pending["secret"])):
                reject(session, user, row, now)
            row.factor = factors.seal(dict(purpose="active", uid=user.id, secret=pending["secret"]))
            row.recovery = pending["hashes"]
        else:
            if row.factor and not (factors.use_otp(row, supplied) or factors.use_recovery(row, supplied)):
                reject(session, user, row, now)
            if action == "disable":
                if not row.factor:
                    raise HTTPException(409, "MFA is already off.")
                row.factor, row.recovery, row.last_step = None, [], -1
            else:
                codes = factors.codes()
                row.recovery = [factors.digest(c) for c in codes]
        row.failures = row.locked_until = 0
        user.version += 1
        session.add(event(current.name, "mfa_" + action, "All sessions revoked"))
        session.commit()
        return dict(signed_out=True, codes=codes if action == "codes" else [])


@router.post("/recover")
def recover(data: Reset, request: Request):
    if not signing_key():
        raise HTTPException(404, "Named accounts required")
    throttle(request.client.host if request.client else "local")
    with Session(db.engine) as session:
        lock_accounts(session)
        now = int(time())
        user = session.scalar(select(User).where(User.username == data.username.lower()))
        row = factors.settings(session, user.id) if user else None
        if (not user or not user.active or factors.locked(row, now)
                or factors.digest(data.recovery.get_secret_value().strip()) not in row.recovery
                or (row.factor and not factors.use_otp(row, data.code.get_secret_value()))):
            reject(session, user, row, now)
        user.password_hash = hasher.hash(data.password.get_secret_value())
        user.version += 1
        row.recovery = []
        row.failures = row.locked_until = 0
        session.add(event(user.username, "recovery", "Password reset and recovery codes retired"))
        session.commit()
    return {"signed_out": True}


@router.get("/events")
def events(response: Response, actor: str = "", action: str = "", download: bool = False,
           offset: int = Query(0, ge=0), current=Depends(admin)):
    from .main import csv_cell
    response.headers["Cache-Control"] = "no-store"
    with Session(db.engine) as session:
        query = select(Activity).order_by(Activity.id.desc())
        if actor.strip():
            query = query.where(Activity.actor.icontains(actor.strip(), autoescape=True))
        if action.strip():
            query = query.where(Activity.action == action.strip())
        if download:
            stream = StringIO(newline="")
            writer = csv.writer(stream)
            writer.writerow(["UTC", "Actor", "Action", "Channel", "Target", "Outcome", "Error"])
            count = 0
            for e in session.scalars(query.execution_options(yield_per=500)):
                writer.writerow([utc(e.created_at).isoformat(), *[csv_cell(v or "") for v in
                                (e.actor, e.action, e.channel, e.filename, e.outcome, e.error)]])
                count += 1
            row = event(current.name, "audit_export", "Filtered audit CSV")
            row.exported = count
            session.add(row)
            session.commit()
            return Response(stream.getvalue(), media_type="text/csv", headers={
                "Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="audit.csv"'})
        total = session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
        def count(model, condition):
            return session.scalar(select(func.count()).select_from(model).where(condition))
        return dict(total=total, locked=count(AccountSecurity, AccountSecurity.locked_until > int(time())),
                    enrolled=count(AccountSecurity, AccountSecurity.factor.is_not(None)),
                    failed=count(Activity, (Activity.action == "login") & (Activity.outcome == "failed")),
                    denied=count(Activity, Activity.action == "denied"),
                    rows=[dict(id=e.id, time=utc(e.created_at), actor=e.actor, action=e.action,
                               target=e.filename, outcome=e.outcome)
                          for e in session.scalars(query.offset(offset).limit(20))])
