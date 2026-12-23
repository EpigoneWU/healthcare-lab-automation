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
        "alembic_version", "activity", "lab_records", "validation_issues"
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
    assert copy_sqlite(path, postgres) == {"lab_records": 1, "validation_issues": 1, "activity": 1}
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
