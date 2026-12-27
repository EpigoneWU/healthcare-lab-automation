from contextlib import closing
import fcntl
import shutil
import sqlite3
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db, main, worker


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.delenv("LAB_EMAIL_ENABLED", raising=False)
    monkeypatch.delenv("LAB_ACCESS_TOKEN", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'worker.db'}")
    sessions = sessionmaker(engine, autoflush=False)
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessions)
    monkeypatch.setattr(main, "SessionLocal", sessions)
    root = tmp_path / "queue"
    (root / "inbox").mkdir(parents=True)
    with TestClient(main.app) as client:
        yield root, client
    engine.dispose()


def sample(root):
    shutil.copyfile("data/synthetic_lab_results.csv", root / "inbox" / "sample.csv")


def test_daily_backup_retry_and_quality(queue, monkeypatch):
    root, client = queue
    sample(root)
    shutil.copyfile("data/synthetic_observations.json", root / "inbox" / "bundle.JSON")
    with patch("app.worker.smtplib.SMTP_SSL") as smtp:
        assert worker.cycle(root, 10)
        smtp.assert_not_called()
    assert len(list((root / "done").glob("*/*"))) == 2
    backup, = (root / "backups").glob("*.sqlite3")
    with closing(sqlite3.connect(backup)) as connection:
        assert connection.execute("SELECT count(*) FROM lab_records").fetchone() == (10,)
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    sample(root)
    assert worker.cycle(root, 10)
    jobs = client.get("/api/jobs").json()
    assert jobs[0]["skipped_duplicates"] == 8
    assert sum(j["action"] == "backup" for j in jobs) == 1
    assert [j["invalid"] for j in jobs if j["action"] == "quality"] == [5]
    assert len(client.get("/api/imports").json()) == 3
    assert client.get("/api/jobs?limit=1").headers["X-Total-Count"] == "5"
    monkeypatch.setenv("LAB_ACCESS_TOKEN", "c" * 40)
    assert client.get("/api/jobs").status_code == 401


def test_bad_input_isolated_and_recovery(queue):
    root, client = queue
    incoming = root / "inbox"
    resumed = root / "processing" / "interrupted"
    resumed.mkdir(parents=True)
    shutil.copyfile("data/synthetic_lab_results.csv", resumed / "resume.csv")
    (incoming / "broken.json").write_text("{")
    (incoming / "oversized.csv").write_bytes(b"x" * (worker.MAX_BYTES + 1))
    (incoming / "ignored.csv").symlink_to(incoming / "broken.json")
    (incoming / ".temp.csv").touch()
    assert not worker.cycle(root, 90)
    assert len(list((root / "failed").glob("*/*"))) == 2
    assert (incoming / "ignored.csv").is_symlink()
    assert (incoming / ".temp.csv").exists()
    assert client.get("/api/summary").json()["total_records"] == 8
    jobs = client.get("/api/jobs").json()
    assert sum(j["outcome"] == "failed" for j in jobs) == 2
    assert all(j["action"] != "quality" for j in jobs)
    assert worker.cycle(root, 90)


def test_delivery_is_opt_in_and_contains_no_record_details(queue, monkeypatch):
    root, client = queue
    for key in ("EMAIL_ENABLED", "EMAIL_FROM", "EMAIL_TO", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv("LAB_" + key, "1" if key == "EMAIL_ENABLED" else "test@example.invalid")
    sample(root)
    with patch("app.worker.smtplib.SMTP_SSL") as smtp:
        assert worker.cycle(root, 10)
        send = smtp.return_value.__enter__.return_value.send_message
        send.assert_called_once()
        body = send.call_args.args[0].get_content()
        assert "threshold" in body and "sample.csv" not in body and "SYN-" not in body
        smtp.side_effect = OSError("secret")
        worker.notify("Backup failed")
    events = client.get("/api/jobs").json()
    assert events[0]["error"] == "Email delivery failed"
    assert "secret" not in str(events)
    assert client.get("/api/summary").json()["total_records"] == 8


def test_lock_and_retry_after_transient_failure(queue):
    root, client = queue
    sample(root)
    with (root / ".lock").open("a") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            worker.cycle(root, 10)
    with patch("app.worker.import_csv", side_effect=OSError), patch("app.worker.backup", side_effect=OSError):
        assert not worker.cycle(root, 10)
    assert not list((root / "backups").iterdir())
    assert len(list((root / "processing").glob("*/*"))) == 1
    assert worker.cycle(root, 10)
    assert client.get("/api/summary").json()["total_records"] == 8
    assert {j["action"] for j in client.get("/api/jobs").json() if j["error"]} == {"job", "backup"}


def test_scheduler_picks_up_new_files_each_cycle(queue, monkeypatch):
    import sys

    root, client = queue
    sample(root)
    ticks = []

    def after_scan(seconds):
        ticks.append(seconds)
        if len(ticks) == 1:
            shutil.copyfile("data/synthetic_observations.json", root / "inbox" / "labs.json")
        else:
            raise KeyboardInterrupt

    monkeypatch.setattr(sys, "argv", ["worker", "--root", str(root), "--interval", "17"])
    with patch("app.worker.time", wraps=worker.time) as clock:
        clock.sleep.side_effect = after_scan
        with pytest.raises(KeyboardInterrupt):
            worker.main()
    assert ticks == [17, 17]
    assert client.get("/api/summary").json()["total_records"] == 10


def test_reporting_catchup_and_retries(queue):
    from datetime import date
    from sqlalchemy import select
    from app.models import Report, Schedule
    from app.reports import run_due
    root, _ = queue
    with db.SessionLocal.begin() as session:
        session.add_all(Schedule(period=p, next_run=date(2024, 1, 1))
                        for p in ("Monthly", "Quarterly", "Annual"))
    with db.SessionLocal.begin() as session:
        run_due(session, date(2024, 3, 1))
    with db.SessionLocal.begin() as session:
        run_due(session, date(2024, 3, 1))
        reports = session.scalars(select(Report)).all()
        assert len(reports) == 5
        assert all(r.actor == "@worker" for r in reports)
        assert any(r.end == date(2024, 2, 29) for r in reports)
        assert any(r.start == date(2023, 10, 1) for r in reports)
        for row in session.scalars(select(Schedule)):
            row.next_run = None
    with db.SessionLocal.begin() as session:
        from app.reports import bounds, today
        monthly = session.scalar(select(Schedule).where(Schedule.period == "Monthly"))
        monthly.next_run = bounds("Monthly", today())[0]
    assert worker.cycle(root, 10)
    assert worker.cycle(root, 10)
    with db.SessionLocal() as session:
        assert len(session.scalars(select(Report)).all()) == 6
