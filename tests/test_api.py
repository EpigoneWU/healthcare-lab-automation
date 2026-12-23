import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db, main

HEADER = b"source_id,patient_id,test_code,result,unit\n"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("LAB_ACCESS_TOKEN", raising=False)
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


def test_paged_search_and_filter(client):
    data = HEADER + b"".join(f"S{i},P{i},GLUCOSE,95,mg/dL\n".encode() for i in range(101))
    data += b"LAST,Case_%,GLUCOSE,-5,mg/dL\n"
    assert upload(client, data).json()["imported"] == 102
    first = client.get("/api/records")
    assert len(first.json()) == 100
    assert first.headers["X-Total-Count"] == "102"
    last = client.get("/api/records?offset=100&limit=2")
    assert [row["source_id"] for row in last.json()] == ["S100", "LAST"]
    for term in ["last", "CASE", "glucose", "_%", "%"]:
        result = client.get("/api/records", params={"search": term, "status": "invalid"})
        assert result.headers["X-Total-Count"] == "1"
        assert result.json()[0]["source_id"] == "LAST"
    assert client.get("/api/records?search=_&status=valid").json() == []
    assert client.get("/api/records?offset=102").json() == []


@pytest.mark.parametrize("route", ["records", "audit", "imports"])
def test_page_limits(client, route):
    assert client.get(f"/api/{route}?offset=-1").status_code == 422
    assert client.get(f"/api/{route}?limit=501").status_code == 422


def test_history_and_audit(client):
    assert client.get("/api/imports").json() == []
    data = HEADER + b"A,P1,GLUCOSE,95,mg/dL\n"
    upload(client, data, "first.csv")
    upload(client, data, "retry.csv")
    assert upload(client, b"bad", "bad.csv").status_code == 400
    history = client.get("/api/imports?limit=2")
    assert history.headers["X-Total-Count"] == "3"
    failure, retry = history.json()
    assert failure["outcome"] == "failed" and failure["error"]
    assert failure["imported"] == 0
    assert retry["skipped_duplicates"] == 1
    assert retry["filename"] == "retry.csv"
    first = client.get("/api/imports?offset=2").json()[0]
    assert first["imported"] == 1 and first["channel"] == "api"
    assert first["created_at"] and first["filename"] == "first.csv"
    assert len(client.get("/api/records/invalid.csv").text.splitlines()) == 1
    audit = client.get("/api/audit?limit=1")
    assert audit.headers["X-Total-Count"] == "4"
    assert audit.json()[0]["action"] == "export"
    assert len(client.get("/api/imports").json()) == 3


def test_export_all_invalid_with_issues(client):
    import csv
    from io import StringIO

    data = HEADER + b"OK,P1,GLUCOSE,95,mg/dL\n"
    data += b"".join(f'I{i},"P,2",GLUCOSE,-5,mg/dL\n'.encode() for i in range(101))
    data += b"=1+1,P1,GLUCOSE,abc,mg/dL\n"
    assert upload(client, data).json()["invalid"] == 102
    response = client.get("/api/records/invalid.csv")
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.DictReader(StringIO(response.text)))
    assert len(rows) == 102 and all(row["source_id"] != "OK" for row in rows)
    assert rows[0]["result"] == "-5" and rows[0]["patient_id"] == "P,2"
    assert "INVALID_RESULT" in rows[0]["issues"]
    assert rows[-1]["source_id"] == "'=1+1"
    assert client.get("/api/audit").json()[0]["exported"] == 102


def test_cli_history_on_existing_database(tmp_path, monkeypatch):
    monkeypatch.delenv("LAB_ACCESS_TOKEN", raising=False)
    import sys
    from app import cli
    from app.models import LabRecord, ValidationIssue

    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    LabRecord.__table__.create(engine)
    ValidationIssue.__table__.create(engine)
    sessions = sessionmaker(engine)
    with sessions.begin() as session:
        session.add(LabRecord(source_id="old", patient_id="P1", test_code="GLUCOSE",
                              result_raw="95", unit="mg/dL", status="valid"))
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(cli, "SessionLocal", sessions)
    monkeypatch.setattr(main, "SessionLocal", sessions)
    path = tmp_path / "demo.csv"
    monkeypatch.setattr(sys, "argv", ["app.cli", str(path)])
    path.write_bytes(HEADER + b"old,P1,GLUCOSE,99,mg/dL\nnew,P2,GLUCOSE,0,mg/dL\n")
    cli.main()
    path.write_bytes(b"wrong header")
    with pytest.raises(ValueError):
        cli.main()
    with TestClient(main.app) as client:
        assert [r["result"] for r in client.get("/api/records").json()] == ["95", "0"]
        failed, success = client.get("/api/imports").json()
        assert failed["outcome"] == "failed" and failed["channel"] == "cli"
        assert success["filename"] == "demo.csv" and success["channel"] == "cli"
        assert success["imported"] == success["skipped_duplicates"] == 1
    engine.dispose()


def test_access_control(client, monkeypatch):
    token = "a" * 40
    monkeypatch.setenv("LAB_ACCESS_TOKEN", token)
    assert client.get("/health").status_code == 200
    for path in ("session", "records", "analytics", "summary", "audit", "imports", "records/invalid.csv"):
        response = client.get("/api/" + path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
    assert upload(client, HEADER).status_code == 401
    client.headers["Authorization"] = "Bearer wrong"
    assert client.get("/api/session").status_code == 401
    client.headers["Authorization"] = "Bearer " + token
    assert client.get("/api/session").json() == {"authenticated": True}
    assert upload(client, HEADER).status_code == 200
    assert len(client.get("/api/audit").json()) == 1


def test_reject_empty_token(monkeypatch):
    monkeypatch.setenv("LAB_ACCESS_TOKEN", "")
    with pytest.raises(RuntimeError, match="LAB_ACCESS_TOKEN"):
        main.configured_token()


def fhir_sample():
    import json
    from pathlib import Path
    return json.loads(Path("data/synthetic_observations.json").read_text())


def send_fhir(client, value):
    import json
    payload = value if isinstance(value, bytes) else json.dumps(value).encode()
    return client.post("/api/fhir/import", files={"file": ("demo.json", payload, "application/fhir+json")})


def test_synthea_mixed_bundle(client):
    bundle = fhir_sample()
    bundle["type"] = "transaction"
    bundle["entry"].append({"resource": {"resourceType": "Patient", "id": "demo"}})
    obs = bundle["entry"][0]["resource"]
    obs["subject"]["reference"] = "urn:uuid:92fb7efc-5cfd-f8d3-927b-42f8ee099531"
    obs["status"] = "preliminary"
    result = send_fhir(client, bundle).json()
    assert result["imported"] == 2 and result["skipped_unsupported"] == 1
    assert send_fhir(client, bundle).json()["skipped_duplicates"] == 2
    rows = client.get("/api/records").json()
    assert [r["test_code"] for r in rows] == ["HEMOGLOBIN", "GLUCOSE"]
    assert rows[0]["format"] == "FHIR"
    assert rows[0]["patient_id"] == obs["subject"]["reference"][9:]
    assert client.get("/api/imports").json()[0]["skipped_unsupported"] == 1
    response = client.get("/api/fhir/export")
    assert response.headers["content-type"].startswith("application/fhir+json")
    entry = response.json()["entry"][0]["resource"]
    for key in ("id", "status", "effectiveDateTime", "valueQuantity", "code"):
        assert entry[key] == obs[key]
    assert client.get("/api/audit").json()[0]["exported"] == 2
    assert send_fhir(client, response.json()).json()["skipped_duplicates"] == 2


def test_fhir_csv_round_trip_and_invalid_exclusion(client):
    upload(client, HEADER + b"synthetic-2,P1,GLUCOSE,95.500,mg/dL\nB,P2,GLUCOSE,-1,mg/dL\n")
    obs = fhir_sample()["entry"][1]["resource"]
    obs["code"]["coding"][0]["code"] = "2345-7"
    assert send_fhir(client, obs).json()["imported"] == 1
    obs["id"] = "invalid"
    obs["valueQuantity"]["code"] = "mmol/L"
    assert send_fhir(client, obs).json()["invalid"] == 1
    response = client.get("/api/fhir/export")
    assert "95.500" in response.text
    bundle = response.json()
    assert len(bundle["entry"]) == 2
    assert bundle["entry"][1]["resource"]["code"]["coding"][0]["code"] == "2345-7"
    assert send_fhir(client, bundle).json()["skipped_duplicates"] == 2


@pytest.mark.parametrize("change", [
    {"id": "not valid"}, {"status": "no"}, {"subject": {"reference": "Practitioner/X"}},
    {"valueQuantity": {"value": True}}, {"valueQuantity": {"value": "95"}},
    {"code": {}}, {"effectiveDateTime": "2026-02-31"}, {"valueString": "bad"},
])
def test_fhir_rollback(client, change):
    doc = fhir_sample()
    doc["entry"][1]["resource"].update(change)
    assert send_fhir(client, doc).status_code == 400
    assert client.get("/api/records").json() == []
    audit = client.get("/api/audit").json()
    assert len(audit) == 1 and audit[0]["outcome"] == "failed"


def test_fhir_errors_and_auth(client, monkeypatch):
    assert client.get("/api/fhir/export").json() == {"resourceType": "Bundle", "type": "collection"}
    for bad in (b"{", b"\xff", b"[]", {"resourceType": "Patient"}):
        assert send_fhir(client, bad).status_code == 400
    assert send_fhir(client, b"x" * (main.MAX_UPLOAD_SIZE + 1)).status_code == 413
    monkeypatch.setenv("LAB_ACCESS_TOKEN", "z" * 40)
    assert send_fhir(client, fhir_sample()).status_code == 401
    assert client.get("/api/fhir/export").status_code == 401
