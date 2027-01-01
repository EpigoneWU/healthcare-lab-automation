import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app import db, main
from app.migrate import copy_sqlite
from app.pipeline import import_csv


def test_sqlite_upgrade(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'demo.db'}")
    db.upgrade(engine)
    db.upgrade(engine)
    assert set(inspect(engine).get_table_names()) == {
        "alembic_version", "activity", "lab_users", "reviews", "patient_profiles", "cancer_cases", "reports", "report_schedules", "diagnostics", "account_security", "login_sessions", "pair_decisions", "review_assignments", "lab_records", "validation_issues"
    }
    with pytest.raises(ValueError, match="PostgreSQL"):
        copy_sqlite(tmp_path / "demo.db", engine)
    engine.dispose()


@pytest.fixture
def postgres():
    url = os.getenv("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set TEST_POSTGRES_URL for PostgreSQL integration")
    engine = create_engine(url)
    schema = "test_" + uuid4().hex
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        conn.execute(text(f"SET search_path TO {schema}"))
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            conn.execute(text("RESET search_path"))
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        engine.dispose()


def test_postgres_copy_and_api(postgres, monkeypatch, tmp_path):
    path = tmp_path / "source.db"
    source = create_engine(f"sqlite:///{path}")
    db.upgrade(source)
    csv = tmp_path / "demo.csv"
    header = b"source_id,patient_id,test_code,result,unit\n"
    csv.write_bytes(header + b"A,P1,GLUCOSE,-2,mg/dL\n")
    with Session(source) as session:
        import_csv(csv, session)
    source.dispose()
    before = path.read_bytes()
    assert copy_sqlite(path, postgres) == {"lab_records": 1, "validation_issues": 1, "activity": 1, "lab_users": 0, "reviews": 0, "patient_profiles": 0, "cancer_cases": 0, "reports": 0, "report_schedules": 0, "diagnostics": 0, "account_security": 0, "pair_decisions": 0, "review_assignments": 0}
    with pytest.raises(ValueError, match="contains data"):
        copy_sqlite(path, postgres)
    assert path.read_bytes() == before
    monkeypatch.setattr(db, "engine", postgres)
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(postgres, autoflush=False))
    monkeypatch.delenv("LAB_ACCESS_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="LAB_ACCESS_TOKEN"):
        main.configured_token()
    token = "b" * 40
    monkeypatch.setenv("LAB_ACCESS_TOKEN", token)
    with TestClient(main.app) as client:
        assert client.get("/api/summary").status_code == 401
        client.headers["Authorization"] = "Bearer " + token
        assert client.get("/api/summary").json()["validation_issues"] == 1
        data = header + b"B,P2,GLUCOSE,-3,mg/dL\n"
        assert client.post("/api/upload", files={"file": ("new.csv", data)}).json()["imported"] == 1
        assert client.get("/api/records?search=p2").json()[0]["id"] == 2
        assert len(client.get("/api/imports").json()) == 2
        assert client.get("/api/records/invalid.csv").text.count("INVALID_RESULT") == 2
        from pathlib import Path
        payload = Path("data/synthetic_observations.json").read_bytes()
        response = client.post("/api/fhir/import", files={"file": ("labs.json", payload)})
        assert response.json()["imported"] == 2
        assert len(client.get("/api/fhir/export").json()["entry"]) == 2

def test_upgrade_from_sprint_four(tmp_path):
    from alembic import command
    from alembic.config import Config
    from app.models import Activity, LabRecord

    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    cfg = Config()
    cfg.set_main_option("script_location", "app/migrations")
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "001")
        connection.execute(text("""
            INSERT INTO lab_records
            (source_id,patient_id,test_code,result_raw,unit,status,imported_at)
            VALUES ('S1','P1','GLUCOSE','95','mg/dL','valid',CURRENT_TIMESTAMP)
        """))
        connection.execute(text("""
            INSERT INTO activity
            (created_at,action,channel,filename,outcome,imported,invalid,skipped_duplicates,exported)
            VALUES (CURRENT_TIMESTAMP,'import','api','old.csv','success',1,0,0,0)
        """))
    db.upgrade(engine)
    db.upgrade(engine)
    with Session(engine) as session:
        old = session.get(LabRecord, 1)
        assert old.fhir_meta is None and old.result_raw == "95"
        assert session.get(Activity, 1).skipped_unsupported == 0
    engine.dispose()


def test_named_account_transfer(postgres, tmp_path, monkeypatch):
    import secrets
    from app.bootstrap import bootstrap

    path = tmp_path / "named.db"
    source = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(db, "engine", source)
    monkeypatch.setenv("LAB_JWT_SECRET", secrets.token_hex(32))
    password = secrets.token_urlsafe(24)
    credentials = {"username": "owner", "password": password}
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(source, autoflush=False))
    bootstrap("owner", password)
    with TestClient(main.app) as client:
        old = client.post("/api/auth/login", json=credentials).json()["access_token"]
        client.headers["Authorization"] = "Bearer " + old
        file = b"source_id,patient_id,test_code,result,unit\nSRC,P,GLUCOSE,-1,mg/dL\n"
        assert client.post("/api/upload", files={"file": ("test.csv", file)}).status_code == 200
        assert client.post("/api/registry", json=dict(
            patient_id="P", diagnosed="2022-10-10", category="Liver", stage="I")).status_code == 201
        assert client.post("/api/reports", json={"period": "Annual", "start": "2022-01-01"}).status_code == 201
        assert client.put("/api/reports/schedules/Monthly", json={"enabled": True, "version": 0}).status_code == 200
        assert client.put("/api/patients/profile", json=dict(
            patient_id="P", alias="Transfer", birth_year=1980, version=0)).status_code == 200
        assert client.put("/api/tasks/1", json=dict(
            version=0, priority="High", due="2025-10-01", owner="owner")).status_code == 200
        assert client.post("/api/reviews/1", json={
            "action": "start", "reason": "Check", "version": 0}).status_code == 200
        import json
        sample = client.get("/api/integration/example").json()
        assert client.post("/api/integration/import", files={
            "file": ("linked.json", json.dumps(sample))}).status_code == 200
        pairs = b"source_id,patient_id,test_code,result,unit\nA,X,GLUCOSE,1,mg/dL\nB,X,GLUCOSE,1,mg/dL\n"
        assert client.post("/api/upload", files={"file": ("pairs.csv", pairs)}).status_code == 200
        assert client.post("/api/assistant/4/matches/5", json=dict(
            confirmed=True, reason="Same order", version=0, verdict="duplicate",
            statuses=["valid", "valid"])).status_code == 200
    source.dispose()
    counts = copy_sqlite(path, postgres)
    assert counts["review_assignments"] == 1
    assert counts["pair_decisions"] == 1
    assert counts["diagnostics"] == counts["account_security"] == 1
    assert counts["reports"] == counts["report_schedules"] == 1
    assert counts["patient_profiles"] == counts["cancer_cases"] == 1
    assert counts["lab_users"] == counts["reviews"] == 1
    monkeypatch.setattr(db, "engine", postgres)
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(postgres, autoflush=False))
    with TestClient(main.app) as client:
        assert client.get("/api/users", headers={"Authorization": "Bearer " + old}).status_code == 401
        token = client.post("/api/auth/login", json=credentials).json()["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        assert client.get("/api/users").json()[0]["username"] == "owner"
        assert client.post("/api/users", json={**credentials, "username": "member", "role": "viewer"}).status_code == 201
        assert client.patch("/api/users/2", json={"active": False}).status_code == 200
        assert client.get("/api/reports").json()["rows"][0]["cases"] == 1
        assert client.get("/api/reports/1/pdf").content.startswith(b"%PDF")
        assert client.get("/api/registry").json()["rows"][0]["stage"] == "I"
        assert client.post("/api/registry/1/events", json=dict(
            version=1, day="2022-10-11", action="Stage updated", stage="II")).status_code == 200
        assert client.get("/api/integration/reports").json()[0]["results"][0]["record"]["result"] == "84"
        assert client.get("/api/patients?search=Transfer").json()["patients"][0]["alias"] == "Transfer"
        assert client.get("/api/patients/history?patient_id=P").json()["total"] == 1
        assert client.get("/api/reviews").json()[0]["history"][0]["actor"] == "owner"
        for version, action in enumerate(["correct", "validate", "approve"], 1):
            command = {"action": action, "reason": "Verify migration", "version": version}
            if version == 1:
                command["changes"] = {"result": "12"}
            assert client.post("/api/reviews/1", json=command).status_code == 200
        assert client.get("/api/records").json()[0]["result"] == "12"
        assert client.post("/api/assistant/query", json={"intent": "summary"}).json()["counts"]["invalid"] == 0
        assert client.get("/api/assistant/5/matches").json()["history"][0]["verdict"] == "duplicate"
        monitor = client.get("/api/quality/monitor?period=day").json()
        assert monitor["pairs"]["duplicate"] == monitor["totals"]["approved"] == 1
        assert sum(row["total"] for row in monitor["cohorts"]) == 5
        scoped = client.get("/api/quality/monitor?start=2000-01-01&end=2099-12-31").json()
        assert scoped["totals"] == monitor["totals"] and scoped["pairs"] == monitor["pairs"]
        assert client.get("/api/notifications").json() == []
        board = client.get("/api/tasks?mine=true").json()
        assert board["completed"] == 1 and board["rows"][0]["due"] == "2025-10-01"
