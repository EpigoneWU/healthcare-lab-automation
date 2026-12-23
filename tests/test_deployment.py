import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import main


def test_readiness_failure(monkeypatch):
    class Unavailable:
        def execute(self, *args):
            raise OperationalError("private", {}, Exception("connection failed"))

    monkeypatch.setitem(main.app.dependency_overrides, main.get_db, Unavailable)
    client = TestClient(main.app)
    assert client.get("/health").status_code == 200
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


@pytest.fixture
def deployment(tmp_path):
    shutil.copytree(Path(main.__file__).parent, tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    root = tmp_path / "static"
    root.mkdir()
    (root / "index.html").write_text("<title>Lab dashboard</title>")

    def run(code, **settings):
        env = os.environ.copy()
        for key in ("DATABASE_URL", "LAB_ACCESS_TOKEN", "LAB_JWT_SECRET"):
            env.pop(key, None)
        env.update(settings)
        return subprocess.run([sys.executable, "-c", "from app.production import app\n" + code],
                              cwd=tmp_path, env=env, text=True, capture_output=True, timeout=45)
    return run


def test_container_requires_explicit_configuration(deployment):
    missing = deployment("")
    assert missing.returncode and "DATABASE_URL" in missing.stderr
    no_token = deployment("", DATABASE_URL="sqlite:///test.db")
    assert no_token.returncode and "LAB_ACCESS_TOKEN" in no_token.stderr


def test_container_routes(deployment):
    result = deployment("""
from fastapi.testclient import TestClient
with TestClient(app) as client:
    assert 'Lab dashboard' in client.get('/').text
    assert client.get('/ready').json() == {'status': 'ready'}
    assert client.get('/api/records').status_code == 401
    assert client.get('/api/records', headers={'Authorization':'Bearer ' + 'a'*40}).json() == []
    assert client.get('/test.db').status_code == 404
    assert client.get('/app/main.py').status_code == 404
""", DATABASE_URL="sqlite:///test.db", LAB_ACCESS_TOKEN="a" * 40)
    assert result.returncode == 0, result.stderr
