"""Opt-in, single-runner directory queue for synthetic laboratory data."""
import argparse
import csv
from datetime import datetime, timezone
from email.message import EmailMessage
import fcntl
import logging
import os
from pathlib import Path
import smtplib
import ssl
import time
from uuid import uuid4

from . import db
from .reports import run_due
from .backups import backup
from .fhir import import_fhir
from .models import Activity
from .pipeline import import_csv, record_failure

log = logging.getLogger("lab.worker")
MAX_BYTES = 5 * 1024 * 1024


def audit(action, name, error=None, **counts):
    with db.SessionLocal.begin() as session:
        session.add(Activity(action=action, filename=name, channel="worker",
                             outcome="failed" if error else "success", error=error, **counts))


def notify(reason):
    # No patient data, filenames, database URLs or exception text in notifications.
    log.warning("alert=%s", reason)
    if os.getenv("LAB_EMAIL_ENABLED") != "1":
        return
    try:
        message = EmailMessage()
        message["From"] = os.environ["LAB_EMAIL_FROM"]
        message["To"] = os.environ["LAB_EMAIL_TO"]
        message["Subject"] = "Healthcare Lab worker alert"
        message.set_content(reason + ". Review the Automation tab in your workspace.")
        with smtplib.SMTP_SSL(os.environ["LAB_SMTP_HOST"], int(os.getenv("LAB_SMTP_PORT", "465")),
                              context=ssl.create_default_context(), timeout=15) as mail:
            mail.login(os.environ["LAB_SMTP_USER"], os.environ["LAB_SMTP_PASSWORD"])
            mail.send_message(message)
    except Exception as exc:
        log.error("email_failed=%s", type(exc).__name__)
        audit("email", reason, "Email delivery failed")
        return
    audit("email", reason)


def process(path, root, threshold):
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("File too large")
        with db.SessionLocal() as session:
            if path.suffix.lower() == ".csv":
                counts = import_csv(path, session, channel="worker")
            else:
                counts = import_fhir(path.read_bytes(), session, path.name, channel="worker")
    except (csv.Error, ValueError, ArithmeticError, RecursionError) as exc:
        log.error("input_rejected=%s", type(exc).__name__)
        with db.SessionLocal() as session:
            record_failure(session, path.name, "worker", "Invalid input or file exceeds 5 MiB")
        path.parent.rename(root / "failed" / path.parent.name)
        notify("Import rejected")
        return False

    path.parent.rename(root / "done" / path.parent.name)
    log.info("imported=%d invalid=%d duplicates=%d", counts["imported"], counts["invalid"],
             counts["skipped_duplicates"])
    if counts["invalid"] and counts["invalid"] * 100 >= threshold * counts["imported"]:
        audit("quality", path.name, imported=counts["imported"], invalid=counts["invalid"])
        notify("Invalid record threshold reached")
    return True


def cycle(root, threshold):
    """Resume interrupted files before claiming new arrivals. One lock per queue."""
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("inbox", "processing", "done", "failed", "backups"):
            (root / name).mkdir(mode=0o700, exist_ok=True)
        pending = root / "processing"
        for source in sorted((root / "inbox").iterdir()):
            if (source.is_symlink() or not source.is_file() or source.name.startswith(".")
                    or source.suffix.lower() not in {".csv", ".json"}):
                continue
            folder = pending / f"{time.time_ns()}-{uuid4().hex}"
            folder.mkdir(mode=0o700)
            source.rename(folder / source.name)
        ok = True
        for folder in sorted(pending.iterdir()):
            if folder.is_symlink() or not folder.is_dir():
                continue
            for path in list(folder.iterdir()):
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    if not process(path, root, threshold):
                        ok = False
                except Exception as exc:
                    # Infrastructure failures keep unarchived inputs for another attempt.
                    ok = False
                    log.error("job_failed=%s", type(exc).__name__)
                    audit("job", path.name, "Processing interrupted")
                    notify("Background job failed")
            if folder.exists() and not any(folder.iterdir()):
                folder.rmdir()

        day = datetime.now(timezone.utc).date().isoformat()
        try:
            with db.SessionLocal.begin() as session:
                run_due(session, datetime.now(timezone.utc).date())
        except Exception as exc:
            log.error("report_failed=%s", type(exc).__name__)
            ok = False
        extension = "sqlite3" if db.engine.dialect.name == "sqlite" else "dump"
        target = root / "backups" / f"lab-{day}.{extension}"
        if not target.exists():
            try:
                backup(db.engine, target)
            except Exception as exc:
                log.error("backup_failed=%s", type(exc).__name__)
                audit("backup", target.name, "Backup failed")
                notify("Database backup failed")
                ok = False
            else:
                audit("backup", target.name)
                log.info("backup=success")
        return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".lab-worker"))
    parser.add_argument("--interval", type=int, default=300, help="Seconds between scans")
    parser.add_argument("--threshold", type=int, default=10, help="Alert at this invalid percentage")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if args.interval < 1 or not 1 <= args.threshold <= 100:
        parser.error("Interval must be positive and threshold must be 1–100")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db.init_db()
    while True:
        try:
            ok = cycle(args.root, args.threshold)
        except Exception as exc:
            log.error("cycle_failed=%s", type(exc).__name__)
            ok = False
        if args.once:
            return 0 if ok else 1
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
