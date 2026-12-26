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
    send("approve", 6, who=owner)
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
