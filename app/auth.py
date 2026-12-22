import os
import secrets

from fastapi import Depends, HTTPException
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


def require_access(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    expected = configured_token()
    if expected is None:
        return
    if not credentials or not secrets.compare_digest(credentials.credentials.encode(), expected.encode()):
        raise HTTPException(401, "Access token required", headers={"WWW-Authenticate": "Bearer"})
