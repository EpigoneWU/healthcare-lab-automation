"""Optional TOTP and single-use recovery codes for named accounts."""
import hashlib
import json
import os
import secrets
from time import time

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
import pyotp
from sqlalchemy import select

from .models import AccountSecurity


def settings(session, uid):
    row = session.scalar(select(AccountSecurity).where(AccountSecurity.user_id == uid))
    if row is None:
        row = AccountSecurity(user_id=uid)
        session.add(row)
        session.flush()
    return row


def cipher():
    from .auth import local_signing_key, signing_key
    key = os.getenv("LAB_MFA_KEY")
    if key is None:
        key = local_signing_key("mfa-key")
    if not key or key in (signing_key(), os.getenv("LAB_ACCESS_TOKEN")):
        raise HTTPException(503, "Configure an independent MFA key.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, TypeError):
        raise HTTPException(503, "Check the MFA key.") from None


def seal(data):
    return cipher().encrypt(json.dumps(data).encode()).decode()


def unseal(value, ttl=None):
    try:
        return json.loads(cipher().decrypt(value.encode(), ttl=ttl))
    except InvalidToken:
        if ttl:
            raise HTTPException(400, "Setup expired. Start again.") from None
        raise HTTPException(503, "Restore the MFA encryption key.") from None


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def codes():
    return [secrets.token_hex(16) for _ in range(8)]


def use_recovery(row, value):
    hashed = digest(value)
    remaining = [v for v in row.recovery if not secrets.compare_digest(v, hashed)]
    if len(remaining) == len(row.recovery):
        return False
    row.recovery = remaining
    return True


def use_otp(row, value, secret=None):
    if len(value) != 6 or not value.isascii() or not value.isdecimal():
        return False
    if secret is None:
        data = unseal(row.factor)
        if data.get("uid") != row.user_id or data.get("purpose") != "active":
            return False
        secret = data["secret"]
    otp = pyotp.TOTP(secret)
    step = int(time()) // otp.interval
    for counter in (step, step - 1, step + 1):
        if counter > row.last_step and otp.verify(value, for_time=counter * otp.interval):
            row.last_step = counter
            return True
    return False


def locked(row, now):
    if row.locked_until and row.locked_until <= now:
        row.locked_until = row.failures = 0
    return row.locked_until > now


def failure(row, now):
    row.failures += 1
    if row.failures >= 5:
        row.locked_until = now + 600
