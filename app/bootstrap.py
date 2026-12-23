"""Create the first administrator interactively on the database host."""
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db
from .auth import CreateUser, add_user, signing_key, lock_accounts
from .models import User


def bootstrap(username, password):
    if not signing_key():
        raise ValueError("Set LAB_JWT_SECRET first")
    try:
        data = CreateUser(username=username, password=password, role="admin")
    except ValidationError:
        raise ValueError("Use a 3–48 character username and a 15–128 character passphrase") from None
    db.init_db()
    with Session(db.engine) as session, session.begin():
        lock_accounts(session)
        if session.scalar(select(User.id).limit(1)) is not None:
            raise ValueError("Accounts already exist")
        add_user(session, data, "@bootstrap")


if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("Run this command in an interactive terminal.")
    username = input("First administrator username: ")
    password = getpass.getpass("New passphrase: ")
    if password != getpass.getpass("Confirm passphrase: "):
        raise SystemExit("Passphrases differ")
    try:
        bootstrap(username, password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print("Administrator created")
