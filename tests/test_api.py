import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db, main

HEADER = b"source_id,patient_id,test_code,result,unit\n"


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(engine, autoflush=False))
    with TestClient(main.app) as client:
        yield client
    engine.dispose()


def upload(client, content, name="labs.csv"):
    return client.post("/api/upload", files={"file": (name, content, "text/csv")})


def test_empty_database(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/summary").json() == {
        "total_records": 0, "valid_records": 0, "invalid_records": 0,
        "validation_issues": 0, "data_quality_pass_rate": None,
    }
    assert client.get("/api/records").json() == []
    assert client.get("/api/analytics").json() == {
        "status_distribution": [], "issue_distribution": [], "test_distribution": [],
    }


def test_upload_retry_and_distributions(client):
    blank = b",P2,GLUCOSE,95,mg/dL\n"
    data = HEADER + b"A,P1,GLUCOSE,95,mg/dL\n A ,P1,GLUCOSE,-1,mg/dL\n" + blank * 2
    first = upload(client, data).json()
    assert (first["imported"], first["invalid"], first["skipped_duplicates"]) == (3, 2, 1)
    retry = upload(client, data, "copy.csv").json()
    assert (retry["imported"], retry["invalid"], retry["skipped_duplicates"]) == (0, 0, 4)
    assert client.get("/api/summary").json() == {
        "total_records": 3, "valid_records": 1, "invalid_records": 2,
        "validation_issues": 2, "data_quality_pass_rate": 33.33,
    }
    assert client.get("/api/records?status=valid").json()[0]["result"] == "95"
    rows = client.get("/api/records?status=invalid&limit=1").json()
    assert len(rows) == 1 and rows[0]["issues"][0]["code"] == "MISSING_FIELD"
    stats = client.get("/api/analytics").json()
    assert {r["name"]: r["value"] for r in stats["status_distribution"]} == {"valid": 1, "invalid": 2}
    assert stats["issue_distribution"] == [{"code": "MISSING_FIELD", "count": 2}]
    assert stats["test_distribution"] == [{"test_code": "GLUCOSE", "count": 3}]
    assert upload(client, HEADER + blank.replace(b"P2", b"P3")).json()["imported"] == 1


@pytest.mark.parametrize("query,code", [("status=bad", 400), ("limit=0", 422), ("limit=501", 422)])
def test_record_parameters(client, query, code):
    assert client.get(f"/api/records?{query}").status_code == code


@pytest.mark.parametrize("name,data", [
    ("bad.txt", HEADER), ("empty.csv", b""), ("encoding.csv", b"\xff"),
    ("columns.csv", b"source_id,result\nA,12\n"),
])
def test_bad_upload(client, name, data):
    assert upload(client, data, name).status_code == 400
    assert client.get("/api/records").json() == []


def test_size_limit(client):
    assert upload(client, b"x" * (main.MAX_UPLOAD_SIZE + 1)).status_code == 413
