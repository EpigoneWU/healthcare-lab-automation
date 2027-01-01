import secrets
from time import time

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app import auth, db, main
from app.bootstrap import bootstrap
from app.models import User


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'accounts.db'}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(engine, autoflush=False))
    monkeypatch.setattr(auth, "_attempts", {})
    monkeypatch.setenv("LAB_JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("LAB_ACCESS_TOKEN", "a" * 40)
    password = secrets.token_urlsafe(24)
    bootstrap("Owner", password)
    with TestClient(main.app) as client:
        yield client, password
    engine.dispose()


def login(client, username, password):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def headers(client, user, password):
    result = login(client, user, password)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def add(client, admin, role, password):
    response = client.post("/api/users", headers=admin, json={
        "username": role, "password": password, "role": role
    })
    assert response.status_code == 201 and "password" not in response.text
    return "/api/users/" + str(response.json()["id"])


def test_bootstrap_and_legacy_lockout(workspace, monkeypatch):
    client, password = workspace
    with pytest.raises(ValueError, match="already exist"):
        bootstrap("another", password)
    with Session(db.engine) as session:
        owner = session.scalar(select(User))
        assert owner.password_hash.startswith("$argon2id$") and password not in owner.password_hash
    assert client.get("/api/session", headers={"Authorization": "Bearer " + "a"*40}).status_code == 401
    assert login(client, "owner", "bad-password-not-valid").status_code == 401
    assert client.get("/api/records").status_code == 401
    monkeypatch.delenv("LAB_JWT_SECRET")
    monkeypatch.delenv("LAB_ACCESS_TOKEN")
    with pytest.raises(RuntimeError, match="Accounts exist"):
        auth.check_mode()
    assert client.get("/api/summary").status_code == 503


def test_permissions_and_attribution(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("viewer", "analyst"):
        add(client, owner, role, password)
    viewer = headers(client, "viewer", password)
    analyst = headers(client, "analyst", password)
    for path in ("summary", "analytics", "records", "session"):
        assert client.get("/api/" + path, headers=viewer).status_code == 200
    for path in ("users", "audit", "imports", "jobs", "records/invalid.csv", "fhir/export"):
        assert client.get("/api/" + path, headers=viewer).status_code == 403
    for path in ("users", "audit"):
        assert client.get("/api/" + path, headers=analyst).status_code == 403
    files = {"file": ("test.csv", b"source_id,patient_id,test_code,result,unit\nA,P1,GLUCOSE,88,mg/dL\n")}
    for path in ("upload", "fhir/import"):
        assert client.post("/api/" + path, headers=viewer, files=files).status_code == 403
    assert client.post("/api/upload", headers=analyst, files=files).status_code == 200
    assert client.get("/api/fhir/export", headers=analyst).status_code == 200
    assert client.get("/api/records/invalid.csv", headers=analyst).status_code == 200
    assert client.get("/api/imports", headers=analyst).json()[0]["actor"] == "analyst"
    result = client.get("/api/audit", headers=owner)
    assert all(e["actor"] == "analyst" for e in result.json()[:3])
    assert any(e["actor"] == "viewer" and e["action"] == "denied" for e in result.json())
    assert password not in result.text and "Bearer" not in result.text


def test_revocation_and_account_lifecycle(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    target = add(client, owner, "analyst", password)
    old = headers(client, "analyst", password)
    assert client.patch(target, headers=old, json={"role": "admin"}).status_code == 403
    assert client.patch("/api/users/1", headers=owner, json={"active": False}).status_code == 409
    assert client.patch(target, headers=owner, json={"role": "viewer"}).status_code == 200
    assert client.get("/api/session", headers=old).status_code == 401
    current = headers(client, "analyst", password)
    assert client.get("/api/session", headers=current).json()["role"] == "viewer"
    assert client.patch(target, headers=owner, json={"active": False}).status_code == 200
    assert client.get("/api/session", headers=current).status_code == 401
    assert login(client, "analyst", password).status_code == 401
    new = secrets.token_hex(20)
    assert client.patch(target, headers=owner, json={"active": True, "password": new}).status_code == 200
    assert login(client, "analyst", password).status_code == 401
    current = headers(client, "analyst", new)
    assert client.post("/api/auth/logout", headers=current).status_code == 200
    assert client.get("/api/records", headers=current).status_code == 401


def test_expiry_and_input_redaction(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    short = "short-example"
    assert short not in login(client, "owner", short).text
    payload = {"username": "OWNER", "password": password, "role": "admin"}
    assert client.post("/api/users", headers=owner, json=payload).status_code == 409
    payload["role"] = "invalid"
    invalid = client.post("/api/users", headers=owner, json=payload)
    assert invalid.status_code == 422 and password not in invalid.text
    assert "password" not in client.get("/api/users", headers=owner).text
    now = int(time())
    expired = jwt.encode({"sub": "1", "iat": now - 80, "exp": now - 10, "ver": 1,
                          "iss": auth.ISSUER, "aud": auth.AUDIENCE},
                         auth.signing_key(), algorithm="HS256")
    assert client.get("/api/session", headers={"Authorization": "Bearer " + expired}).status_code == 401


def test_personal_password_and_throttle(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    new = secrets.token_urlsafe(24)
    url = "/api/auth/password"
    assert client.post(url, headers=owner, json={"current_password": new, "new_password": new}).status_code == 403
    assert client.post(url, headers=owner, json={"current_password": password, "new_password": new}).status_code == 200
    assert client.get("/api/session", headers=owner).status_code == 401
    assert login(client, "owner", password).status_code == 401
    assert login(client, "owner", new).status_code == 200
    for _ in range(20):
        auth.throttle("isolated")
    with pytest.raises(auth.HTTPException) as exc:
        auth.throttle("isolated")
    assert exc.value.status_code == 429


def test_private_local_signing_key(tmp_path, monkeypatch):
    monkeypatch.delenv("LAB_JWT_SECRET", raising=False)
    monkeypatch.delenv("LAB_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(auth, "LOCAL_ROOT", tmp_path)
    engine = create_engine(f"sqlite:///{tmp_path / 'healthcare.db'}")
    monkeypatch.setattr(db, "engine", engine)
    assert auth.signing_key() is None
    directory = tmp_path / ".env.accounts"
    directory.mkdir(mode=0o700)
    key = directory / "signing-key"
    secret = secrets.token_hex(32)
    key.write_text(secret)
    key.chmod(0o600)
    assert auth.signing_key() == secret
    key.chmod(0o644)
    with pytest.raises(RuntimeError, match="private"):
        auth.signing_key()
    key.chmod(0o600)
    directory.chmod(0o755)
    with pytest.raises(RuntimeError, match="private"):
        auth.signing_key()
    directory.chmod(0o700)
    target = key.rename(directory / "other")
    key.symlink_to(target)
    with pytest.raises(RuntimeError, match="private"):
        auth.signing_key()
    monkeypatch.setenv("LAB_JWT_SECRET", "x" * 64)
    assert auth.signing_key() == "x" * 64
    monkeypatch.delenv("LAB_JWT_SECRET")
    monkeypatch.setattr(db, "engine", create_engine("sqlite://"))
    assert auth.signing_key() is None
    engine.dispose()


def test_review_flow(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("viewer", "analyst"):
        add(client, owner, role, password)
    viewer = headers(client, "viewer", password)
    analyst = headers(client, "analyst", password)
    assert set(client.get("/api/quality", headers=viewer).json().values()) == {None}
    files = {"file": ("rows.csv", b"source_id,patient_id,test_code,result,unit\n,P,GLUCOSE,no,g/dL\nB,P,GLUCOSE,1,mg/dL\n")}
    assert client.post("/api/upload", files=files, headers=owner).status_code == 200
    assert client.get("/api/reviews", headers=viewer).status_code == 403
    row, = client.get("/api/reviews", headers=analyst).json()
    assert row["original"]["source_id"] == ""
    assert client.get("/api/quality", headers=owner).json() == {
        "Completeness": 50, "Accuracy proxy": 50, "Consistency": 50, "Validity": 50, "Uniqueness": 100}

    def send(action, version, status=200, who=analyst, **changes):
        r = client.post(f"/api/reviews/{row['id']}", headers=who, json={
            "action": action, "version": version, "reason": "Check fixture", "changes": changes})
        assert r.status_code == status, r.text

    send("start", 0, 403, viewer)
    send("start", 0)
    send("start", 0, 409)
    send("approve", 1, 409, owner)
    send("correct", 1, result="25")
    send("validate", 2, 422)
    send("correct", 2, unit="mg/dL", source_id="B")
    send("validate", 3)
    send("approve", 4, 403)
    send("approve", 4, 409, owner)
    send("correct", 4, source_id="A")
    send("validate", 5)
    assert client.get("/api/records", headers=viewer).json()[0]["result"] == "no"
    assert client.get("/api/quality/monitor", headers=analyst).json()["totals"] == dict(
        total=2, active=1, pending=0, approved=0)
    send("approve", 6, who=owner)
    assert client.get("/api/quality/monitor", headers=owner).json()["totals"] == dict(
        total=2, active=0, pending=0, approved=1)
    send("correct", 7, 409, result="29")
    assert not client.get("/api/reviews", headers=owner).json()
    item, = client.get("/api/reviews?approved=true", headers=owner).json()
    assert item["original"]["result"] == "no"
    assert item["history"][-1]["actor"] == "owner"
    assert item["history"][0]["actor"] == "analyst"
    assert item["history"][-1]["fields"]["result"] == "25"
    assert client.get("/api/summary", headers=owner).json()["validation_issues"] == 0
    assert client.post("/api/upload", files=files, headers=owner).json()["skipped_duplicates"] == 2
    assert client.get("/api/quality", headers=owner).json()["Uniqueness"] == 50


def test_review_fhir_round_trip(workspace):
    import json
    from pathlib import Path
    client, password = workspace
    client.headers.update(headers(client, "owner", password))
    obs = json.loads(Path("data/synthetic_observations.json").read_text())["entry"][0]["resource"]
    obs["valueQuantity"]["value"] = -1
    assert client.post("/api/fhir/import", files={"file": ("obs.json", json.dumps(obs))}).status_code == 200
    row, = client.get("/api/reviews").json()
    path = f"/api/reviews/{row['id']}"
    command = {"action": "start", "version": 0, "reason": "   "}
    assert client.post(path, json=command).status_code == 422
    command["reason"] = "Verify source"
    assert client.post(path, json=command).status_code == 200
    for field in ("source_id", "test_code"):
        assert client.post(path, json={**command, "action": "correct", "version": 1,
                                      "changes": {field: "OTHER"}}).status_code == 422
    for version, action in enumerate(["correct", "validate", "approve"], 1):
        edits = {"result": "12"} if action == "correct" else {}
        assert client.post(path, json={**command, "action": action, "version": version,
                                      "changes": edits}).status_code == 200
    result = client.get("/api/fhir/export").json()["entry"][0]["resource"]
    assert result["id"] == obs["id"]
    assert result["code"]["coding"][0]["code"] == obs["code"]["coding"][0]["code"]
    assert result["valueQuantity"]["value"] == 12
    assert client.get("/api/audit").json()[1]["action"] == "review"


def test_patient_directory_and_permissions(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("viewer", "analyst"):
        add(client, owner, role, password)
    analyst = headers(client, "analyst", password)
    viewer = headers(client, "viewer", password)
    base = "/api/patients"
    details = dict(patient_id="P1", alias="Fixture_1", birth_year=1990, version=0)
    assert client.get(base).status_code == 401
    for path in (base, base + "/history?patient_id=P1"):
        assert client.get(path, headers=viewer).status_code == 403
    for role in (viewer, analyst):
        assert client.put(base + "/profile", headers=role, json=details).status_code == 403
    client.headers.update(owner)
    assert client.get(base).json() == {"missing": 0, "detached": 0, "patients": []}
    assert client.put(base + "/profile", json=details).status_code == 404
    data = (b"source_id,patient_id,test_code,result,unit\n"
            b"A,P1,GLUCOSE,80,mg/dL\nB,P1,GLUCOSE,85,mg/dL\nC,P1,GLUCOSE,-1,mg/dL\n"
            b"D,p1,GLUCOSE,90,mg/dL\nE,,GLUCOSE,1,mg/dL\nF,P1,HEMOGLOBIN,11,g/dL\n")
    assert client.post("/api/upload", files={"file": ("history.csv", data)}).status_code == 200
    response = client.get(base + "?limit=1", headers=analyst)
    assert response.headers["X-Total-Count"] == "2" and response.json()["missing"] == 1
    assert client.get(base + "?status=valid").json()["patients"][0]["patient_id"] == "p1"
    row, = client.get(base + "?status=invalid").json()["patients"]
    assert (row["patient_id"], row["total"], row["invalid"]) == ("P1", 4, 1)
    assert client.put(base + "/profile", json={**details, "birth_year": 9999}).status_code == 422
    assert client.put(base + "/profile", json=details).json() == {"version": 1}
    assert client.put(base + "/profile", json=details).status_code == 409
    assert client.get(base + "?search=%25").json()["patients"] == []
    found, = client.get(base + "?search=fixture_").json()["patients"]
    assert found["birth_year"] == 1990
    assert client.get("/api/audit").json()[0]["action"] == "profile"
    result = client.get(base + "/history?patient_id=P1&limit=2", headers=analyst).json()
    assert result["total"] == 4 and [p["result"] for p in result["points"]] == ["80", "85", "11"]
    assert [e["source"] for e in result["rows"]] == ["F", "C"]
    assert result["rows"][1]["issues"]
    assert client.get(base + "/history?patient_id=unknown").status_code == 404
    assert client.get(base + "/history?patient_id=%20").status_code == 422


def test_patient_link_follows_approval(workspace):
    client, password = workspace
    client.headers.update(headers(client, "owner", password))
    data = b"source_id,patient_id,test_code,result,unit\nA,OLD,GLUCOSE,-1,mg/dL\n"
    client.post("/api/upload", files={"file": ("link.csv", data)})
    assert client.put("/api/patients/profile", json=dict(
        patient_id="OLD", alias="Previous", birth_year=None, version=0)).status_code == 200
    for v, action in enumerate(["start", "correct", "validate", "approve"]):
        assert client.get("/api/patients/history?patient_id=OLD").status_code == 200
        changes = {"patient_id": "NEW", "result": "15"} if action == "correct" else {}
        assert client.post("/api/reviews/1", json=dict(
            version=v, action=action, reason="Verify link", changes=changes)).status_code == 200
    assert client.get("/api/patients/history?patient_id=OLD").status_code == 404
    directory = client.get("/api/patients").json()
    assert directory["detached"] == 1 and directory["patients"][0]["alias"] == ""
    assert client.get("/api/patients/history?patient_id=NEW").json()["rows"][0]["approved"]


def test_registry_cohort_and_roles(workspace):
    import csv
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("analyst", "viewer"):
        add(client, owner, role, password)
    analyst = headers(client, "analyst", password)
    viewer = headers(client, "viewer", password)
    path = "/api/registry"
    annual = path + "/annual?year=2023"
    case = dict(patient_id="P", category="Lung", diagnosed="2023-01-01", stage="II")
    assert client.get(path).status_code == 401
    for url in (path, annual, annual + "&download=true", path + "/insights"):
        assert client.get(url, headers=viewer).status_code == 403
    assert client.post(path, json=case, headers=viewer).status_code == 403
    client.headers.update(analyst)
    assert client.get(path + "/insights").json()["groups"] == []
    assert client.get(annual).json()["total"]["completion"]["percent"] is None
    assert client.post(path, json=case).status_code == 404
    data = b"source_id,patient_id,test_code,result,unit\nA,P,GLUCOSE,1,mg/dL\n"
    assert client.post("/api/upload", files={"file": ("link.csv", data)}).status_code == 200
    assert client.post(path, json={**case, "category": "Other"}).status_code == 422
    assert client.post(path, json=case).status_code == 201
    assert client.post(path, json=case).status_code == 409
    assert client.post(path, json={**case, "category": "Breast"}).status_code == 201

    def add_event(version, action, day="2023-01-02", cid=1, status=200, **extra):
        response = client.post(f"{path}/{cid}/events", json=dict(
            version=version, action=action, day=day, **extra))
        assert response.status_code == status, response.text

    add_event(1, "Completed", status=409)
    add_event(1, "Stage updated", "2022-12-01", stage="III", status=422)
    add_event(1, "Stage updated", stage="III")
    add_event(1, "Treatment started", treatment="Other", status=409)
    add_event(2, "Treatment started", status=422)
    add_event(2, "Treatment started", treatment="Surgery")
    add_event(3, "Completed")
    add_event(4, "Follow-up scheduled", due="2023-01-01", status=422)
    add_event(4, "Follow-up scheduled", due="2023-02-01")
    add_event(5, "Follow-up attended", "2023-02-01")
    add_event(6, "Follow-up scheduled", "2023-02-01", due="2023-12-01")
    add_event(7, "Follow-up attended", "2024-01-02")
    add_event(1, "Treatment started", cid=2, treatment="Radiotherapy")
    add_event(2, "Transferred", cid=2)
    result = client.get(annual).json()
    assert len(result["groups"]) == 11
    for key in ("completion", "retention", "followup"):
        assert result["total"][key] == {"n": 1, "d": 2, "percent": 50}
    row, = client.get(path + "?category=Lung&patient=p").json()["rows"]
    assert row["stage"] == "III" and row["events"][-1]["actor"] == "analyst"
    report = client.get(annual + "&download=true")
    rows = list(csv.reader(report.text.splitlines()))
    assert len(rows) == 13 and rows[-1][2:4] == ["Total", "2"]
    assert "analyst" not in report.text
    assert client.get("/api/audit", headers=owner).json()[0]["channel"] == "registry"

    groups = client.get(path + "/insights").json()["groups"]
    assert len(groups) == 2
    assert groups[1] == dict(year=2023, month=1, category="Lung", stage="III",
                             status="Completed", cases=1, due=2, attended=1)
    assert client.post(path, json={**case, "diagnosed": "2023-01-02", "category": "Breast"}).status_code == 201
    assert client.post(path, json={**case, "diagnosed": "2023-01-03", "category": "Breast"}).status_code == 201
    new = client.get(path + "/insights", headers=owner).json()["groups"]
    assert len(new) == 3 and sum(r["cases"] for r in new) == 4
    assert any(r["cases"] == 2 and r["status"] == "Not started" for r in new)


def test_report_history_and_exports(workspace, monkeypatch):
    from datetime import date
    from io import BytesIO
    from openpyxl import load_workbook
    from pypdf import PdfReader
    from app import reports
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("analyst", "viewer"):
        add(client, owner, role, password)
    analyst = headers(client, "analyst", password)
    viewer = headers(client, "viewer", password)
    path = "/api/reports"
    schedule = path + "/schedules/Monthly"
    setting = {"enabled": True, "version": 0}
    request = {"period": "Monthly", "start": "2024-02-15"}
    assert client.get(path).status_code == 401
    assert client.get(path, headers=viewer).status_code == 403
    assert client.post(path, headers=viewer, json=request).status_code == 403
    assert client.put(schedule, json=setting, headers=analyst).status_code == 403
    monkeypatch.setattr(reports, "today", lambda: date(2024, 5, 10))
    assert client.put(schedule, json=setting, headers=owner).json()["next_run"] == "2024-06-01"
    assert client.put(schedule, json=setting, headers=owner).status_code == 409
    assert client.put(schedule, json={"enabled": False, "version": 1}, headers=owner).json()["next_run"] is None
    client.headers.update(analyst)
    data = b"source_id,patient_id,test_code,result,unit\nSRC,SECRETID,GLUCOSE,12,mg/dL\n"
    assert client.post("/api/upload", files={"file": ("link.csv", data)}).status_code == 200
    case = dict(patient_id="SECRETID", category="Lung", diagnosed="2024-02-29", stage="II")
    assert client.post("/api/registry", json=case).status_code == 201
    assert client.post(path, json={**request, "period": "Custom", "end": "2024-01-01"}).status_code == 422
    first = client.post(path, json=request).json()
    assert (first["start"], first["end"], first["cases"]) == ("2024-02-01", "2024-02-29", 1)
    assert client.post("/api/registry", json={**case, "category": "Liver"}).status_code == 201
    assert client.post(path, json={**request, "period": "Quarterly"}).json()["end"] == "2024-03-31"
    assert client.post(path, json={**request, "period": "Annual"}).json()["end"] == "2024-05-10"
    result = client.post(path, json=dict(period="Custom", start="2024-02-29", end="2024-02-29"))
    assert result.json()["cases"] == 2
    assert client.get(path + "?limit=1").headers["X-Total-Count"] == "4"
    assert client.get(path + "/1/pdf", headers=viewer).status_code == 403
    pdf = client.get(path + "/1/pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    page, = PdfReader(BytesIO(pdf.content)).pages
    text = page.extract_text()
    assert "SECRETID" not in text and "1 registry case" in text
    book = load_workbook(BytesIO(client.get(path + "/1/xlsx").content))
    assert book.sheetnames == ["Summary", "Registry", "Laboratory"]
    assert book["Summary"]["B10"].value == 1 and len(book["Summary"]._charts) == 1
    assert book["Registry"]["B6"].value == 1
    assert book["Summary"]["D5"].value.startswith("=IF")
    assert client.get(path + "/9999/pdf").status_code == 404
    assert client.get("/api/audit", headers=owner).json()[0]["channel"] == "reports"

def test_report_utc_boundaries_and_immutable_counts(workspace):
    from datetime import datetime, timezone
    from io import BytesIO
    from openpyxl import load_workbook
    from app.models import LabRecord
    client, password = workspace
    client.headers.update(headers(client, "owner", password))
    with Session(db.engine) as session:
        for index, stamp in enumerate(["2024-02-28T23:59:59", "2024-02-29T00:00:00",
                                       "2024-02-29T23:59:59", "2024-03-01T00:00:00"]):
            session.add(LabRecord(source_id=str(index), patient_id="SYN", test_code="GLUCOSE",
                                  result_raw="12", unit="mg/dL", status="valid",
                                  imported_at=datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)))
        session.commit()
    params = {"period": "Custom", "start": "2024-02-29", "end": "2024-02-29"}
    assert client.post("/api/reports", json=params).json()["records"] == 2
    with Session(db.engine) as session:
        session.get(LabRecord, 2).status = "invalid"
        session.commit()
    assert client.post("/api/reports", json=params).json()["records"] == 2
    for number, valid in [(1, 2), (2, 1)]:
        payload = client.get(f"/api/reports/{number}/xlsx").content
        book = load_workbook(BytesIO(payload))
        assert book["Laboratory"]["B5"].value == valid
        assert book["Summary"]["B5"].value == valid
        assert book["Summary"]["C5"].value == 2


def test_linked_integration_permissions_and_replay(workspace):
    import json
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("viewer", "analyst"):
        add(client, owner, role, password)
    viewer = headers(client, "viewer", password)
    analyst = headers(client, "analyst", password)
    base = "/api/integration/"
    for endpoint in ("status", "example", "batches", "reports"):
        assert client.get(base + endpoint).status_code == 401
        assert client.get(base + endpoint, headers=viewer).status_code == 403
    assert client.get(base + "status", headers=analyst).json()["codes"]["718-7"] == "HEMOGLOBIN"
    doc = client.get(base + "example", headers=analyst).json()
    doc["entry"].reverse()
    files = {"file": ("sample.json", json.dumps(doc))}
    assert client.post(base + "import", files=files, headers=viewer).status_code == 403
    assert client.post(base + "import?mapping=profile", files=files, headers=analyst).status_code == 403
    assert client.post(base + "import", files=files, headers=analyst).json() == dict(
        imported=2, invalid=0, skipped_duplicates=0, patients=1, profiles=0, reports=1)
    assert client.get("/api/patients", headers=owner).json()["patients"][0]["birth_year"] is None
    replay = client.post(base + "import?mapping=profile", files=files, headers=owner).json()
    assert replay["skipped_duplicates"] == 2 and replay["reports"] == 0 and replay["profiles"] == 1
    person, = client.get("/api/patients", headers=owner).json()["patients"]
    assert person["birth_year"] == 1990
    report, = client.get(base + "reports", headers=analyst).json()
    assert report["patient"] == "DEMO-16" and report["results"][0]["record"]["result"] == "84"
    assert client.get(base + "batches?limit=1", headers=analyst).headers["X-Total-Count"] == "2"
    doc["entry"][1]["resource"]["valueQuantity"]["value"] = 99
    res = client.post(base + "import", files={"file": ("conflict.json", json.dumps(doc))}, headers=owner)
    assert res.status_code == 422 and "conflicts" in res.text
    assert client.get("/api/summary", headers=owner).json()["total_records"] == 2


def test_linked_batch_rollback_and_result_isolation(workspace):
    import json
    from app.models import LabRecord
    client, password = workspace
    client.headers.update(headers(client, "owner", password))
    base = "/api/integration/"
    doc = client.get(base + "example").json()
    report = doc["entry"][-1]["resource"]
    report["subject"] = {"reference": "Patient/OTHER"}

    def upload():
        return client.post(base + "import?mapping=profile", files={"file": ("panel.json", json.dumps(doc))})

    assert upload().status_code == 422
    assert client.get("/api/summary").json()["total_records"] == 0
    assert not client.get(base + "reports").json()
    event, = client.get(base + "batches").json()
    assert "Entry 4" in event["error"] and event["actor"] == "owner"
    report["subject"]["reference"] = "Patient/DEMO-16"
    report["result"][0]["reference"] = "Observation/missing"
    assert upload().status_code == 422
    report["result"][0]["reference"] = "Observation/demo16-2339-0"
    doc["entry"][1]["resource"]["valueQuantity"]["value"] = -1
    assert upload().json()["invalid"] == 1
    with Session(db.engine) as session:
        session.get(LabRecord, 1).patient_id = "CHANGED"
        session.commit()
    links = client.get(base + "reports").json()[0]["results"]
    assert links[0]["record"] is None and links[1]["record"]["test"] == "HEMOGLOBIN"


def test_linked_import_limits_and_existing_profile(workspace):
    import json
    client, password = workspace
    client.headers.update(headers(client, "owner", password))
    base = "/api/integration/"
    doc = client.get(base + "example").json()

    def send(payload):
        return client.post(base + "import?mapping=profile",
                           files={"file": ("demo.json", payload)})

    assert send(b"{" + b" " * (5 * 1024 * 1024)).status_code == 413
    assert send(b"{").status_code == 422
    assert send(json.dumps({**doc, "entry": doc["entry"] * 126})).status_code == 422
    assert send(json.dumps({**doc, "entry": doc["entry"] * 2})).status_code == 422
    patient = doc["entry"][0]["resource"]
    patient["birthDate"] = "1990-02-30"
    assert send(json.dumps(doc)).status_code == 422
    assert client.get("/api/summary").json()["total_records"] == 0
    patient["birthDate"] = "1990-02-01"
    assert send(json.dumps(doc)).json()["profiles"] == 1
    patient["birthDate"] = "1980"
    assert send(json.dumps(doc)).json()["profiles"] == 0
    assert client.get("/api/patients").json()["patients"][0]["birth_year"] == 1990
    doc["entry"][-1]["resource"]["code"]["text"] = "Changed"
    assert send(json.dumps(doc)).status_code == 422
    assert client.get(base + "reports").json()[0]["label"] == "Synthetic panel"


def test_optional_second_factor(workspace, monkeypatch):
    from cryptography.fernet import Fernet
    import pyotp
    from app import factors
    from app.models import AccountSecurity
    monkeypatch.setenv("LAB_MFA_KEY", Fernet.generate_key().decode())
    client, password = workspace
    owner = headers(client, "owner", password)
    path = "/api/auth/"
    assert not client.get(path + "security", headers=owner).json()["enabled"]
    setup = client.post(path + "mfa/setup", headers=owner, json={"password": password})
    assert setup.headers["cache-control"] == "no-store"
    pending = setup.json()
    assert login(client, "owner", password).status_code == 200
    proof = dict(password=password, ticket=pending["ticket"], code="bad")
    assert client.post(path + "mfa/confirm", headers=owner, json=proof).status_code == 403
    assert not client.get(path + "security", headers=owner).json()["enabled"]
    now = int(time())
    monkeypatch.setattr(factors, "time", lambda: now)
    otp = pyotp.TOTP(pending["secret"])
    proof["code"] = otp.at(now)
    assert client.post(path + "mfa/confirm", headers=owner, json=proof).status_code == 200
    assert client.get(path + "security", headers=owner).status_code == 401

    def attempt(code):
        return client.post(path + "login", json=dict(username="owner", password=password, code=code))

    assert attempt("").status_code == 401
    assert attempt(proof["code"]).status_code == 401
    now += 30
    token = attempt(otp.at(now)).json()["access_token"]
    current = {"Authorization": "Bearer " + token}
    assert attempt(otp.at(now)).status_code == 401
    assert attempt(pending["codes"][0]).status_code == 200
    assert attempt(pending["codes"][0]).status_code == 401
    info = client.get(path + "security", headers=current).json()
    assert info["enabled"] and info["remaining"] == 7
    with Session(db.engine) as session:
        row = session.scalar(select(AccountSecurity))
        assert pending["secret"] not in row.factor and pending["codes"][1] not in row.recovery
    csv = client.get(path + "events?download=true", headers=current).text
    assert all(s not in csv for s in (pending["secret"], pending["ticket"], pending["codes"][0], password, token))
    assert client.post(path + "mfa/disable", headers=current, json={"password": password}).status_code == 403
    now += 30
    assert client.post(path + "mfa/disable", headers=current, json=dict(password=password, code=otp.at(now))).status_code == 200
    assert login(client, "owner", password).status_code == 200


def test_security_lock_sessions_and_imports(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    target = add(client, owner, "analyst", password)
    a = headers(client, "analyst", password)
    b = headers(client, "analyst", password)
    url = "/api/auth/"
    devices = client.get(url + "security", headers=a).json()["sessions"]
    other, = [d for d in devices if not d["current"]]
    endpoint = url + "sessions/" + str(other["id"])
    assert client.delete(endpoint, headers=owner).status_code == 404
    assert client.delete(endpoint, headers=a).status_code == 200
    assert client.get("/api/session", headers=b).status_code == 401
    assert client.get("/api/session", headers=a).status_code == 200
    assert client.get(url + "events", headers=a).status_code == 403
    assert client.patch(target, headers=owner, json={"imports": False}).status_code == 200
    a = headers(client, "analyst", password)
    for path in ("upload", "fhir/import", "integration/import"):
        assert client.post("/api/" + path, headers=a, files={"file": ("x.json", b"{}")}).status_code == 403
    for _ in range(5):
        assert login(client, "analyst", "wrong" + password).status_code == 401
    assert login(client, "analyst", password).status_code == 401
    stats = client.get(url + "events?actor=analyst&action=lock", headers=owner).json()
    assert stats["locked"] == stats["total"] == 1 and stats["failed"] == 6
    assert client.patch(target, headers=owner, json={"unlock": True}).status_code == 200
    assert login(client, "analyst", password).status_code == 200


def test_optional_recovery(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    path = "/api/auth/"
    codes = client.post(path + "mfa/codes", headers=owner, json=dict(password=password)).json()["codes"]
    assert len(set(codes)) == 8
    new = secrets.token_urlsafe(24)
    reset = dict(username="owner", password=new, recovery=codes[0])
    assert client.post(path + "recover", json=reset).status_code == 200
    assert client.post(path + "recover", json=reset).status_code == 403
    assert login(client, "owner", password).status_code == 401
    assert login(client, "owner", new).status_code == 200


def test_mfa_ticket_binding_and_recovery_requires_otp(workspace, monkeypatch):
    from cryptography.fernet import Fernet
    from app import factors
    import pyotp
    monkeypatch.setenv("LAB_MFA_KEY", Fernet.generate_key().decode())
    client, password = workspace
    one = headers(client, "owner", password)
    two = headers(client, "owner", password)
    now = int(time())
    monkeypatch.setattr(factors, "time", lambda: now)
    path = "/api/auth/"
    setup = client.post(path + "mfa/setup", headers=one, json={"password": password}).json()
    otp = pyotp.TOTP(setup["secret"])
    proof = dict(password=password, code=otp.at(now), ticket=setup["ticket"])
    assert client.post(path + "mfa/confirm", headers=two, json=proof).status_code == 403
    assert client.post(path + "mfa/confirm", headers=one, json=proof).status_code == 200
    assert client.get(path + "security", headers=two).status_code == 401
    new = secrets.token_hex(24)
    payload = dict(username="owner", password=new, recovery=setup["codes"][0])
    assert client.post(path + "recover", json=payload).status_code == 403
    now += 30
    assert client.post(path + "recover", json={**payload, "code": otp.at(now)}).status_code == 200
    assert login(client, "owner", new).status_code == 401
    now += 30
    assert client.post(path + "login", json=dict(username="owner", password=new, code=otp.at(now))).status_code == 200


def test_local_assistant(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("viewer", "analyst"):
        add(client, owner, role, password)
    viewer = headers(client, "viewer", password)
    client.headers.update(headers(client, "analyst", password))
    path = "/api/assistant"
    assert client.get(path, headers=viewer).status_code == 403
    assert client.post(path + "/query", headers=viewer, json={"intent": "summary"}).status_code == 403
    assert client.get(path).json()["counts"]["total"] == 0
    assert client.post(path + "/query", json={"intent": "diagnose"}).status_code == 422
    assert client.post(path + "/query", json={"intent": "missing", "text": "private"}).status_code == 422
    data = (b"source_id,patient_id,test_code,result,unit\n"
            b"A,P,GLUCOSE,12,mg/dL\nB,P,GLUCOSE,12,mg/dL\n"
            b"C,P,GLUCOSE,text,g/dL\nD,,XYZ,,\nE,,XYZ,,\n")
    for _ in range(2):
        assert client.post("/api/upload", files={"file": ("test.csv", data)}).status_code == 200
    report = client.get(path).json()
    assert report["counts"] == dict(total=5, summary=5, invalid=3, results=1, units=1,
                                    duplicates=2, missing=2, codes=2)
    assert report["skipped"] == 5
    assert len(client.get(path + "?intent=duplicates&offset=1").json()["items"]) == 1
    row, = client.post(path + "/query", json={"intent": "units"}).json()["items"]
    assert row["source"] == "C" and row["pending"] and len(row["advice"]) == 2
    url = path + "/3/review"
    body = dict(confirmed=True, reason="Check source")
    assert client.post(url, headers=viewer, json=body).status_code == 403
    for patch in ({"confirmed": False}, {"confirmed": 1}, {"reason": " "}, {"action": "approve"}):
        assert client.post(url, json=body | patch).status_code == 422
    assert client.post(path + "/1/review", json=body).status_code == 409
    assert client.post(url, json=body).json() == {"stage": "Under review", "version": 1}
    assert client.post(url, json=body).status_code == 409
    updated = client.get(path).json()
    assert updated["counts"] == report["counts"] and not updated["items"][2]["pending"]
    events = client.get("/api/audit", headers=owner).json()
    assert [(r["action"], r["actor"]) for r in events if r["channel"] == "rules"] == [
        ("assist_confirm", "analyst"), ("assist_query", "analyst")]


def test_pair_decisions(workspace):
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("analyst", "viewer"):
        add(client, owner, role, password)
    viewer = headers(client, "viewer", password)
    client.headers.update(headers(client, "analyst", password))
    data = (b"source_id,patient_id,test_code,result,unit\nA,P,GLUCOSE,12,mg/dL\n"
            b"B,P,GLUCOSE,12,mg/dL\nC,P,GLUCOSE,12,mg/dL\nD,P,GLUCOSE,12.0,mg/dL\n"
            b"E,,GLUCOSE,12,mg/dL\nF,,GLUCOSE,12,mg/dL\n")
    assert client.post("/api/upload", files={"file": ("pairs.csv", data)}).status_code == 200
    before = client.get("/api/records").json()
    path = "/api/assistant/1/matches"
    assert client.get(path, headers=viewer).status_code == 403
    first = client.get(path).json()
    assert first["total"] == 2 and first["history"] == []
    assert [row["source"] for row in first["rows"]] == ["A", "B"]
    assert client.get(path + "?offset=1").json()["rows"][1]["source"] == "C"
    assert client.get(path + "?offset=2").status_code == 404
    assert client.get("/api/assistant/5/matches").status_code == 404
    body = dict(verdict="uncertain", version=0, reason="No observation time",
                confirmed=True, statuses=["valid", "valid"])
    url = path + "/2"
    assert client.post(url, json=body, headers=viewer).status_code == 403
    for patch in ({"confirmed": False}, {"reason": " "}, {"verdict": "merge"}, {"actor": "owner"}):
        assert client.post(url, json=body | patch).status_code == 422
    for peer in ("1", "4", "99"):
        assert client.post(path + "/" + peer, json=body).status_code == 409
    assert client.post(url, json=body | {"statuses": ["invalid", "valid"]}).status_code == 409
    assert client.post(url, json=body).json()["version"] == 1
    reverse = "/api/assistant/2/matches/1"
    assert client.post(reverse, json=body).status_code == 409
    assert client.post(reverse, headers=owner, json=body | {
        "version": 1, "verdict": "repeat", "reason": "Separate orders"}).status_code == 200
    decisions = client.get(path).json()["history"]
    assert [(r["actor"], r["verdict"]) for r in decisions] == [("owner", "repeat"), ("analyst", "uncertain")]
    assert client.get(path + "?offset=1").json()["history"] == []
    assert client.get("/api/records").json() == before
    events = client.get("/api/audit", headers=owner).json()
    assert len([e for e in events if e["action"] == "pair_decision"]) == 2
    assert client.get("/api/quality/monitor").json()["pairs"] == dict(
        total=3, pending=2, duplicate=0, repeat=1, uncertain=0)


def test_monitor_periods(workspace):
    from datetime import datetime, timezone
    from app.models import LabRecord

    client, password = workspace
    owner = headers(client, "owner", password)
    add(client, owner, "viewer", password)
    path = "/api/quality/monitor"
    assert client.get(path, headers=headers(client, "viewer", password)).status_code == 403
    client.headers.update(owner)
    empty = client.get(path).json()
    assert empty["cohorts"] == [] and empty["pairs"]["total"] == empty["totals"]["total"] == 0
    assert client.get(path + "?period=year").status_code == 422
    data = (b"source_id,patient_id,test_code,result,unit\nA,P,GLUCOSE,12,mg/dL\n"
            b"B,P,GLUCOSE,13,mg/dL\nC,P,GLUCOSE,error,g/dL\n")
    for _ in range(2):
        assert client.post("/api/upload", files={"file": ("dates.csv", data)}).status_code == 200
    with Session(db.engine) as session:
        for i, (month, day) in enumerate([(1, 31), (2, 1), (2, 2)], 1):
            session.get(LabRecord, i).imported_at = datetime(2025, month, day, tzinfo=timezone.utc)
        session.commit()
    assert client.get(path).json()["cohorts"] == [
        dict(period="2025-02", total=2, pending=1, active=0, approved=0),
        dict(period="2025-01", total=1, pending=0, active=0, approved=0)]
    days = client.get(path + "?period=day").json()["cohorts"]
    assert [d["period"] for d in days] == ["2025-02-02", "2025-02-01", "2025-01-31"]


def test_quality_exports(workspace):
    from datetime import datetime, timezone
    from io import BytesIO
    from openpyxl import load_workbook
    from pypdf import PdfReader
    from app.models import LabRecord

    client, password = workspace
    owner = headers(client, "owner", password)
    add(client, owner, "viewer", password)
    add(client, owner, "analyst", password)
    viewer = headers(client, "viewer", password)
    client.headers.update(headers(client, "analyst", password))
    path = "/api/quality/monitor?period=day"
    for suffix in ("&start=2025-01-01", "&start=2025-02-01&end=2025-01-01", "&format=doc"):
        assert client.get(path + suffix).status_code == 422
    for fmt in ("xlsx", "pdf"):
        assert client.get(path + "&format=" + fmt, headers=viewer).status_code == 403
    empty = client.get(path + "&format=pdf")
    assert "No populated periods" in PdfReader(BytesIO(empty.content)).pages[0].extract_text()
    data = (b"source_id,patient_id,test_code,result,unit\n"
            b"A,PRIVATEID,GLUCOSE,12,mg/dL\nB,PRIVATEID,GLUCOSE,12,mg/dL\nC,PRIVATEID,GLUCOSE,x,g/dL\n")
    assert client.post("/api/upload", files={"file": ("dates.csv", data)}).status_code == 200
    with Session(db.engine) as session:
        for i, stamp in enumerate(["2025-01-31T23:59:59", "2025-02-01T00:00:00", "2025-02-01T23:59:59.999999"], 1):
            session.get(LabRecord, i).imported_at = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
        session.commit()
    assert client.get(path).json()["pairs"]["total"] == 1
    url = path + "&start=2025-02-01&end=2025-02-01"
    report = client.get(url).json()
    assert report["pairs"]["total"] == 0 and report["totals"]["total"] == 2
    export = client.get(url + "&format=xlsx")
    assert "quality-day-2025-02-01-to-2025-02-01.xlsx" in export.headers["content-disposition"]
    book = load_workbook(BytesIO(export.content))
    assert book.active["A3"].value == report["summary"]
    assert list(book["Import trends"].values)[5] == ("2025-02-01", 2, .5, .5, 1, 0, 0)
    pdf = client.get(url + "&format=pdf")
    text = PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    assert "50.0%" in text and "PRIVATEID" not in text and "2025-01-31" not in text
    events = client.get("/api/audit", headers=owner).json()
    assert events[0]["action"] == "export" and events[0]["actor"] == "analyst"


def test_local_notifications(workspace):
    from datetime import timedelta
    from app.models import LabRecord, utc_now

    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("analyst", "viewer"):
        add(client, owner, role, password)
    path = "/api/notifications"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=headers(client, "viewer", password)).status_code == 403
    client.headers.update(headers(client, "analyst", password))
    assert client.get(path).json() == []
    for arg in ("days=0", "rise=101", "rate=0", "pairs=-1"):
        assert client.get(path + "?" + arg).status_code == 422

    def upload(rows):
        data = b"source_id,patient_id,test_code,result,unit\n" + rows
        assert client.post("/api/upload", files={"file": ("PRIVATE.csv", data)}).status_code == 200

    upload(b"A,PRIVATE,GLUCOSE,12,mg/dL\n")
    batch = b"B,PRIVATE,GLUCOSE,12,mg/dL\nC,PRIVATE,GLUCOSE,error,mg/dL\n"
    upload(batch)
    with Session(db.engine) as session:
        session.get(LabRecord, 3).imported_at = utc_now() - timedelta(days=8)
        session.commit()
    first = client.get(path + "?rate=50&rise=50")
    assert "PRIVATE" not in first.text
    assert [n["kind"] for n in first.json()] == ["rate", "rise", "review", "pairs"]
    assert client.get(path + "?rate=51&rise=51&days=9&pairs=2").json() == []
    upload(batch)
    assert client.get(path + "?rate=50&rise=50").json() == first.json()
    assert client.post("/api/assistant/3/review", json=dict(confirmed=True, reason="Verify")).status_code == 200
    assert client.post("/api/assistant/1/matches/2", json=dict(
        confirmed=True, reason="Separate", version=0, verdict="repeat", statuses=["valid", "valid"])).status_code == 200
    assert [n["kind"] for n in client.get(path).json()] == ["rate", "rise"]
    upload(b"D,PRIVATE,GLUCOSE,32,mg/dL\n")
    assert client.get(path).json() == []


def test_task_assignment_and_personal_alerts(workspace):
    from app.models import utc_now
    client, password = workspace
    owner = headers(client, "owner", password)
    for role in ("viewer", "analyst"):
        add(client, owner, role, password)
    viewer = headers(client, "viewer", password)
    analyst = headers(client, "analyst", password)
    client.headers.update(owner)
    path = "/api/tasks"
    assert client.get(path).json()["rows"] == []
    assert client.get(path, headers=viewer).status_code == 403
    data = b"source_id,patient_id,test_code,result,unit\nA,P,GLUCOSE,x,g/dL\nB,P,GLUCOSE,2,mg/dL\nC,P,GLUCOSE,-1,mg/dL\n"
    assert client.post("/api/upload", files={"file": ("work.csv", data)}).status_code == 200
    assert client.get(path).json()["users"] == ["analyst", "owner"]
    assert client.get(path, headers=analyst).json()["users"] == []
    assert client.get(path + "?mine=true").json()["rows"] == []
    body = dict(version=0, owner="analyst", priority="High", due="2001-01-01")
    url = path + "/3"
    assert client.put(path + "/2", json=body).status_code == 409
    assert client.put(url, json=body, headers=viewer).status_code == 403
    for patch in ({"owner": "viewer"}, {"priority": "Other"}, {"due": "bad"}, {"stage": "Approved"}):
        assert client.put(url, json=body | patch).status_code == 422
    assert client.put(url, json=body | {"owner": "owner"}, headers=analyst).status_code == 403
    assert client.put(url, json=body, headers=analyst).json()["version"] == 1
    assert client.put(url, json=body).status_code == 409
    card, = client.get(path + "?mine=true", headers=analyst).json()["rows"]
    assert card["overdue"] and card["stage"] == "Pending" and card["id"] == 3
    assert client.get(path).json()["rows"][0] == card
    assert len(client.get("/api/reviews?record_id=3").json()) == 1

    def alerts(headers):
        return [a for a in client.get("/api/notifications", headers=headers).json() if a["kind"] == "tasks"]

    assert not alerts(owner) and "Overdue: 1" in alerts(analyst)[0]["detail"]
    assert client.put(url, json=body | dict(version=1, owner="owner", due=str(utc_now().date()))).json()["version"] == 2
    assert not alerts(analyst) and "Due today: 1" in alerts(owner)[0]["detail"]
    assert client.put(url, json=body | {"version": 2}, headers=analyst).status_code == 403
    for version, action in enumerate(["start", "correct", "validate", "approve"]):
        cmd = dict(version=version, action=action, reason="Synthetic test")
        if action == "correct":
            cmd["changes"] = {"result": "15"}
        assert client.post("/api/reviews/3", json=cmd).status_code == 200
    done = client.get(path + "?mine=true").json()
    assert done["completed"] == 1 and done["average_hours"] >= 0
    assert done["rows"][0]["stage"] == "Approved" and not alerts(owner)
    assert client.put(url, json=body | {"version": 2}).status_code == 409
    audit = client.get("/api/audit?limit=100").json()
    assert {a["actor"] for a in audit if a["action"] == "assignment"} == {"owner", "analyst"}
