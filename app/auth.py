import os
import secrets
from pathlib import Path
import stat

from collections import deque
from dataclasses import dataclass
from threading import Lock
from time import monotonic, time
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Activity, User, LoginSession, AccountSecurity
from . import factors
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db

bearer = HTTPBearer(auto_error=False)


def configured_token():
    token = os.getenv("LAB_ACCESS_TOKEN")
    if token is None and db.engine.dialect.name == "sqlite":
        return None
    if not token or len(token) < 32 or not token.isascii() or not token.isalnum():
        raise RuntimeError("Set LAB_ACCESS_TOKEN to at least 32 ASCII letters or digits.")
    return token


Role = Literal["admin", "analyst", "viewer"]
ISSUER = "healthcare-lab"
AUDIENCE = "lab-workspace"
TTL = 1800
hasher = PasswordHasher()
router = APIRouter(prefix="/api", tags=["Accounts"])


LOCAL_ROOT = Path(__file__).resolve().parent.parent


def local_signing_key(filename="signing-key"):
    """Only the default project SQLite database may use this private file."""
    url = db.engine.url
    if (url.get_backend_name() != "sqlite" or not url.database
            or Path(url.database).resolve() != LOCAL_ROOT / "healthcare.db"):
        return None
    folder = LOCAL_ROOT / ".env.accounts"
    path = folder / filename
    if not folder.exists() or (filename == "mfa-key" and not path.exists()):
        return None
    for entry, kind in ((folder, stat.S_ISDIR), (path, stat.S_ISREG)):
        info = entry.lstat()
        if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError("Local account settings must be private to their owner.")
    return path.read_text(encoding="ascii").strip()


def signing_key():
    key = os.getenv("LAB_JWT_SECRET")
    if key is None:
        key = local_signing_key()
    if key is not None and (len(key) < 32 or not key.isascii() or not key.isprintable() or key.isspace()):
        raise RuntimeError("Set LAB_JWT_SECRET to an independent random secret of at least 32 characters.")
    if key and key == os.getenv("LAB_ACCESS_TOKEN"):
        raise RuntimeError("Use a signing key independent of the legacy token.")
    return key


def check_mode():
    if signing_key() is None:
        configured_token()
        with Session(db.engine) as session:
            if session.scalar(select(User.id).limit(1)) is not None:
                raise RuntimeError("Accounts exist. Restore LAB_JWT_SECRET before starting the API.")


@dataclass(frozen=True)
class Principal:
    name: str
    role: str
    user_id: int | None = None
    version: int | None = None
    session_id: int | None = None


def event(actor, action, target, error=None):
    return Activity(actor=actor, action=action, channel="account", filename=target,
                    outcome="failed" if error else "success", error=error)


def unauthorized():
    return HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})


def require_access(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    token = credentials.credentials if credentials else ""
    key = signing_key()
    if key is None:
        with Session(db.engine) as session:
            if session.scalar(select(User.id).limit(1)) is not None:
                raise HTTPException(503, "Account configuration required")
        expected = configured_token()
        if expected and not secrets.compare_digest(token.encode(), expected.encode()):
            raise unauthorized()
        current = Principal("@shared" if expected else "@local", "legacy")
    else:
        try:
            claims = jwt.decode(token, key, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE,
                                options={"require": ["exp", "iat", "sub", "ver", "jti"]})
            uid = int(claims["sub"])
        except (jwt.InvalidTokenError, ValueError, TypeError):
            raise unauthorized() from None
        with Session(db.engine) as session:
            user = session.get(User, uid)
            if not user or not user.active or user.version != claims["ver"]:
                raise unauthorized()
            device = session.scalar(select(LoginSession).where(
                LoginSession.session_key == claims["jti"], LoginSession.user_id == uid,
                LoginSession.version == user.version, LoginSession.expires > int(time())))
            if not device:
                raise unauthorized()
            current = Principal(user.username, user.role, user.id, user.version, device.id)
    request.state.actor = current.name
    return current


def authorize(current, allowed):
    if current.role not in allowed:
        with Session(db.engine) as session:
            session.add(event(current.name, "denied", "Restricted operation", "Insufficient role"))
            session.commit()
        raise HTTPException(403, "Insufficient role")
    return current


def analyst(current=Depends(require_access)):
    return authorize(current, {"admin", "analyst", "legacy"})


def importer(current=Depends(analyst)):
    if current.role == "analyst":
        with Session(db.engine) as session:
            allowed = session.scalar(select(AccountSecurity.imports).where(AccountSecurity.user_id == current.user_id))
        if allowed is False:
            authorize(current, {"admin"})
    return current


def audit_reader(current=Depends(require_access)):
    return authorize(current, {"admin", "legacy"})


def admin(current=Depends(require_access)):
    return authorize(current, {"admin"})


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,47}$")
    password: SecretStr = Field(min_length=15, max_length=128)


class Login(Credentials):
    code: SecretStr = Field(default=SecretStr(""), max_length=64)


class CreateUser(Credentials):
    role: Role


class ChangeUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role | None = None
    active: bool | None = None
    imports: bool | None = None
    unlock: bool = False
    password: SecretStr | None = Field(default=None, min_length=15, max_length=128)


def public(user):
    return {"id": user.id, "username": user.username, "active": user.active, "role": user.role}


def lock_accounts(session):
    if session.get_bind().dialect.name == "sqlite":
        session.execute(text("BEGIN IMMEDIATE"))
    else:
        session.execute(text("LOCK TABLE lab_users IN SHARE ROW EXCLUSIVE MODE"))


def check_admin(session, current):
    lock_accounts(session)
    actor = session.get(User, current.user_id)
    if not actor.active or actor.role != "admin" or actor.version != current.version:
        raise unauthorized()


def add_user(session, data, actor):
    user = User(username=data.username.lower(), role=data.role,
                password_hash=hasher.hash(data.password.get_secret_value()))
    session.add_all([user, event(actor, "create", user.username + " / " + user.role)])
    session.flush()
    return public(user)


# Per-process burst limit. Production deployments also need an upstream rate limit.
_attempts = {}
_lock = Lock()
_dummy = hasher.hash(secrets.token_urlsafe(32))


def throttle(host):
    now = monotonic()
    with _lock:
        for key in list(_attempts):
            if _attempts[key][-1] <= now - 60:
                del _attempts[key]
        recent = _attempts.setdefault(host, deque())
        while recent and recent[0] <= now - 60:
            recent.popleft()
        if len(recent) >= 20:
            raise HTTPException(429, "Too many login attempts", headers={"Retry-After": "60"})
        recent.append(now)


@router.post("/auth/login")
def login(data: Login, request: Request, response: Response):
    key = signing_key()
    if not key:
        raise HTTPException(404, "Named accounts are disabled")
    throttle(request.client.host if request.client else "local")
    with Session(db.engine) as session:
        lock_accounts(session)
        now = int(time())
        user = session.scalar(select(User).where(User.username == data.username.lower()))
        protection = factors.settings(session, user.id) if user and user.active else None
        blocked = protection and factors.locked(protection, now)
        try:
            valid = hasher.verify(user.password_hash if user else _dummy, data.password.get_secret_value())
        except VerificationError:
            valid = False
        if protection and valid and not blocked and protection.factor:
            supplied = data.code.get_secret_value().strip()
            valid = factors.use_otp(protection, supplied) or factors.use_recovery(protection, supplied)
        if not protection or not valid or blocked:
            if protection and not blocked:
                factors.failure(protection, now)
                if protection.locked_until:
                    session.add(event(user.username, "lock", "Login paused", "Too many attempts"))
            session.add(event(user.username if protection else "@anonymous", "login", "Workspace", "Authentication failed"))
            session.commit()
            raise unauthorized()
        protection.failures = protection.locked_until = 0
        session.execute(delete(LoginSession).where(LoginSession.expires <= now))
        sid = secrets.token_urlsafe(32)
        agent = request.headers.get("user-agent", "")
        browser = next((name for tag, name in (("Edg/", "Edge"), ("Firefox/", "Firefox"),
                        ("Chrome/", "Chrome"), ("Safari/", "Safari")) if tag in agent), "Other client")
        platform = next((name for name in ("Android", "iPhone", "iPad", "Windows", "Macintosh", "Linux")
                         if name in agent), "Unknown OS")
        session.add(LoginSession(user_id=user.id, version=user.version, session_key=sid,
                                 device=f"{browser} / {platform}", expires=now + TTL))
        token = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": str(user.id), "jti": sid,
                            "iat": now, "exp": now + TTL, "ver": user.version},
                           key, algorithm="HS256")
        result = {"access_token": token, "token_type": "bearer", "expires_in": TTL, "imports": protection.imports, **public(user)}
        session.add(event(user.username, "login", "Workspace"))
        session.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/auth/logout")
def logout(current=Depends(require_access)):
    if current.user_id:
        with Session(db.engine) as session, session.begin():
            session.get(User, current.user_id).version = User.version + 1
            session.add(event(current.name, "logout", "All sessions"))
    return {"signed_out": True}


@router.get("/users")
def users(current=Depends(admin)):
    with Session(db.engine) as session:
        states = {r.user_id: r for r in session.scalars(select(AccountSecurity))}
        return [dict(public(u), imports=states[u.id].imports if u.id in states else True,
                     locked=u.id in states and states[u.id].locked_until > time(),
                     mfa=u.id in states and bool(states[u.id].factor))
                for u in session.scalars(select(User).order_by(User.username))]


@router.post("/users", status_code=201)
def create(data: CreateUser, current=Depends(admin)):
    try:
        with Session(db.engine) as session, session.begin():
            check_admin(session, current)
            return add_user(session, data, current.name)
    except IntegrityError:
        raise HTTPException(409, "Username unavailable") from None


@router.patch("/users/{user_id}")
def change(user_id: int, data: ChangeUser, current=Depends(admin)):
    if current.user_id == user_id:
        raise HTTPException(409, "Another administrator must change your account")
    with Session(db.engine) as session, session.begin():
        # Serialize admin changes so concurrent edits cannot disable every administrator.
        check_admin(session, current)
        user = session.get(User, user_id)
        if not user:
            raise HTTPException(404, "Unknown account")
        changes = []
        if data.role is not None:
            user.role = data.role
            changes.append(data.role)
        if data.active is not None:
            user.active = data.active
            changes.append("enabled" if data.active else "disabled")
        if data.imports is not None or data.unlock or data.password:
            protection = factors.settings(session, user.id)
            if data.imports is not None:
                protection.imports = data.imports
                changes.append("analyst imports " + ("on" if data.imports else "off"))
            if data.unlock or data.password:
                protection.failures = protection.locked_until = 0
                changes.append("unlocked")
        if data.password:
            protection.recovery = []
            user.password_hash = hasher.hash(data.password.get_secret_value())
            changes.append("password reset")
        if not changes:
            raise HTTPException(400, "No changes")
        user.version = User.version + 1
        session.add(event(current.name, "change", user.username + " / " + ", ".join(changes)))
        return public(user)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(min_length=15, max_length=128)
    new_password: SecretStr = Field(min_length=15, max_length=128)


@router.post("/auth/password")
def change_password(data: PasswordChange, current=Depends(require_access)):
    if not current.user_id:
        raise HTTPException(403, "Named account required")
    with Session(db.engine) as session, session.begin():
        lock_accounts(session)
        user = session.get(User, current.user_id)
        if not user.active or user.version != current.version:
            raise unauthorized()
        try:
            hasher.verify(user.password_hash, data.current_password.get_secret_value())
        except VerificationError:
            raise HTTPException(403, "Current password is incorrect") from None
        if data.current_password == data.new_password:
            raise HTTPException(400, "Choose a different password")
        protection = factors.settings(session, user.id)
        protection.recovery = []
        user.password_hash = hasher.hash(data.new_password.get_secret_value())
        user.version = User.version + 1
        session.add(event(user.username, "password", "All sessions revoked"))
    return {"signed_out": True}
