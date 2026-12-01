import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="rover-test-")
os.environ["ROVER_DISABLE_DOTENV"] = "1"  # ignore the developer's backend/.env
# Tests never touch your Turso database: they use a throwaway libSQL file (Turso's engine) in a temp folder.
_db = Path(_tmp, 'test.db').as_posix()
# ROVER_TEST_DATABASE_URL runs them against a throwaway libSQL server, e.g. sqlite+libsql://127.0.0.1:18080?secure=false
os.environ["DATABASE_URL"] = os.environ.get("ROVER_TEST_DATABASE_URL") or f"sqlite+libsql:///{_db}"
os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"  # unreachable on purpose
os.environ["ROVER_ENV"] = "test"
os.environ["EMAIL_BACKEND"] = "console"
os.environ["DEPLOYMENT_BASE_DOMAIN"] = "onrover.test"
os.environ["ROVER_WORK_DIR"] = str(Path(_tmp, "builds"))
os.environ["TRAEFIK_ROUTES_DIR"] = str(Path(_tmp, "routes"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.api.routes import services as services_routes  # noqa: E402
from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import ratelimit  # noqa: E402
from app.services import email as email_svc  # noqa: E402
from app.services.quotas import seed_plans  # noqa: E402
from app.workers import queue  # noqa: E402

services_routes.RESOLVE_GIT_HOSTS = False


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_plans(db)
        db.commit()
    ratelimit.reset()
    email_svc.OUTBOX.clear()
    yield


@pytest.fixture(autouse=True)
def local_worker_online(monkeypatch):
    """By default a Rover worker for region 'local' is online; tests change this explicitly."""
    from app.services import regions
    online = {"local"}
    monkeypatch.setattr(regions, "ONLINE", lambda: set(online))
    return online


@pytest.fixture
def jobs(monkeypatch):
    recorded = []
    monkeypatch.setattr(queue, "ENQUEUE", lambda job, **kw: recorded.append((job, kw)))
    return recorded


def make_client() -> TestClient:
    return TestClient(app, headers={"X-Rover-Client": "web"})


@pytest.fixture
def client():
    return make_client()


# Throwaway credential for temporary test users (not a secret).
TEST_PASSWORD = "-".join(["correct", "horse", "9"])


def register(client: TestClient, email="ada@example.com", password=TEST_PASSWORD, verify=True) -> dict:
    r = client.post("/api/auth/register", json={"email": email, "password": password, "name": "Ada"})
    assert r.status_code == 201, r.text
    if verify:
        token = latest_token("verify-email")
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    return r.json()


def email_text(msg) -> str:
    """Plain-text part of a sent email (they are multipart: text + HTML)."""
    return msg.get_body(preferencelist=("plain",)).get_content()


def latest_code() -> str:
    """The 6-digit code in the most recent email (never in the subject)."""
    import re
    return re.search(r"code: (\d{6})", email_text(email_svc.OUTBOX[-1])).group(1)


def latest_token(kind: str) -> str:
    body = email_text(email_svc.OUTBOX[-1])
    return body.split(f"/{kind}?token=")[1].split()[0]


@pytest.fixture
def user(client):
    me = register(client)
    return {"client": client, "org_id": me["organizations"][0]["id"], "me": me}


def make_project(client, org_id, name="Web") -> dict:
    r = client.post(f"/api/orgs/{org_id}/projects", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def service_payload(project_id: str, **overrides) -> dict:
    body = {"project_id": project_id, "name": "API Server", "runtime": "auto",
            "source": {"type": "public_git", "repo_url": "https://github.com/acme/api", "branch": "main"},
            "env_vars": [{"key": "DATABASE_URL", "value": "postgres://secret-value", "is_secret": True},
                         {"key": "LOG_LEVEL", "value": "debug", "is_secret": False}]}
    body.update(overrides)
    return body
