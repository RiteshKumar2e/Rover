"""Private-beta controls, infrastructure status and per-service Quick Tunnels."""
import json

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.models import Domain, Service
from app.workers import pipeline
from rover_engine.orchestration.runner import CommandResult
from tests.conftest import TEST_PASSWORD, make_client, make_project, register, service_payload


def test_signup_allowlist_blocks_uninvited_emails(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "signup_allowlist", "ada@example.com, @acme.io")
    body = {"email": "eve@evil.test.com", "password": TEST_PASSWORD, "name": "Eve"}
    r = client.post("/api/auth/register", json={**body, "email": "eve@example.org"})
    assert r.status_code == 403 and "invite list" in r.json()["detail"]
    assert client.post("/api/auth/register", json={**body, "email": "dev@acme.io"}).status_code == 201
    other = make_client()
    assert other.post("/api/auth/register", json={**body, "email": "ada@example.com"}).status_code == 201


def test_oauth_signup_respects_allowlist(client, monkeypatch):
    from app.api.routes import auth as auth_routes
    from app.services import oauth

    monkeypatch.setattr(get_settings(), "signup_allowlist", "@acme.io")
    monkeypatch.setattr(oauth, "EXCHANGE", {"github": lambda code, verifier: oauth.Identity(
        provider="github", provider_user_id="42", email="x@other.com", name="X")})
    start = client.get("/api/auth/oauth/github/start", follow_redirects=False)
    if start.status_code != 302:  # provider not configured in tests: call the user factory directly
        with SessionLocal() as db:
            try:
                auth_routes._create_user(db, "x@other.com", "", "X", None, verified=True)
            except auth_routes.SignupNotAllowed:
                return
        raise AssertionError("uninvited sign-up was allowed")
    state = start.headers["location"].split("state=")[1].split("&")[0]
    done = client.get(f"/api/auth/oauth/github/callback?code=c&state={state}", follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"].endswith("/login?error=not_invited")


def test_trusted_repos_not_enforced_by_default(user, jobs, monkeypatch):
    """A leftover TRUSTED_REPOS must not block users (the old private-beta gate)."""
    monkeypatch.setattr(get_settings(), "trusted_repos", "rover-samples")
    p = make_project(user["client"], user["org_id"])
    assert user["client"].post("/api/services", json=service_payload(p["id"])).status_code == 201  # acme/api


def test_allowlist_policy_enforced_on_create_and_deploy(user, jobs, monkeypatch):
    c = user["client"]
    p = make_project(c, user["org_id"])
    monkeypatch.setattr(get_settings(), "repository_policy", "allowlist")
    monkeypatch.setattr(get_settings(), "trusted_repos", "rover-samples")
    refused = c.post("/api/services", json=service_payload(p["id"]))  # acme/api
    assert refused.status_code == 403 and "repository policy" in refused.json()["detail"]
    ok = c.post("/api/services", json=service_payload(
        p["id"], source={"type": "public_git", "repo_url": "https://github.com/rover-samples/hello", "branch": "main"}))
    assert ok.status_code == 201, ok.text
    monkeypatch.setattr(get_settings(), "trusted_repos", "someone-else")
    assert c.post(f"/api/services/{ok.json()['id']}/deploys", json={}).status_code == 403
    monkeypatch.setattr(get_settings(), "trusted_repos", "")  # allowlist with an empty list allows nothing
    assert c.post(f"/api/services/{ok.json()['id']}/deploys", json={}).status_code == 403


def test_turso_database_url_alias(monkeypatch):
    monkeypatch.setenv("ROVER_ENV", "development")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://rover-acme.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "tok")
    assert Settings().database_url == "libsql://rover-acme.turso.io"


def test_infrastructure_status_reports_real_state(user, monkeypatch):
    monkeypatch.setattr(get_settings(), "platform_admins", "ada@example.com")  # operators only
    data = user["client"].get("/api/infrastructure").json()
    assert data["database"]["ok"] and data["database"]["kind"] == "test" and data["database"]["latency_ms"] is not None
    assert data["queue"]["ok"] is False and "Redis unreachable" in data["queue"]["error"]  # tests point at a dead port
    assert data["workers"] == [] and data["app_tunnel"]["running"] is False and data["app_tunnel"]["url"] is None
    assert data["beta"]["max_concurrent_builds"] == 1
    assert make_client().get("/api/infrastructure").status_code == 401


class TunnelDocker:
    def __init__(self, logs: str):
        self.logs, self.calls = logs, []

    def run(self, args, **kw):
        self.calls.append(args)
        if args[:2] == ["docker", "inspect"]:
            return CommandResult(1, "No such object")
        if args[:2] == ["docker", "logs"]:
            return CommandResult(0, self.logs)
        return CommandResult(0, "abc123")


def test_service_tunnel_records_newest_url_and_is_removed(user, jobs, monkeypatch):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"], deploy_now=False)).json()
    s = get_settings()
    monkeypatch.setattr(s, "service_tunnels", True)
    monkeypatch.setattr(s, "traefik_container", "rover-traefik")
    fake = TunnelDocker("INF | https://old-one.trycloudflare.com\nINF restarted\n|  https://new-two.trycloudflare.com  |\n")
    monkeypatch.setattr(pipeline, "RUNNER", fake)
    url = pipeline.ensure_tunnel(svc["slug"], svc["id"])
    assert url == "https://new-two.trycloudflare.com"
    run = next(a for a in fake.calls if a[:2] == ["docker", "run"])
    assert "--cap-drop=ALL" in run and "--read-only" in run and f"rover-net-{svc['slug']}" in run
    assert "--http-host-header" in run and "/var/run/docker.sock" not in " ".join(run)
    detail = c.get(f"/api/services/{svc['id']}").json()
    assert detail["url"] == url and detail["url_is_temporary"] is True
    with SessionLocal() as db:
        d = db.query(Domain).filter_by(service_id=svc["id"], kind="tunnel").one()
        dom_id = d.id
    assert c.delete(f"/api/domains/{dom_id}").status_code == 409  # managed by Rover
    pipeline.remove_tunnel(svc["slug"], svc["id"])
    with SessionLocal() as db:
        assert db.query(Domain).filter_by(service_id=svc["id"], kind="tunnel").count() == 0
    assert c.get(f"/api/services/{svc['id']}").json()["url_is_temporary"] is False


def test_tunnels_off_by_default(user, jobs):
    assert get_settings().service_tunnels is False
    with SessionLocal() as db:
        assert pipeline.ensure_tunnel("x", "y") is None
        assert db.query(Service).count() == 0


def test_build_slot_limits_concurrency():
    assert pipeline._BUILD_SLOTS.acquire(blocking=False)
    try:
        assert not pipeline._BUILD_SLOTS.acquire(blocking=False)  # MAX_CONCURRENT_BUILDS=1
    finally:
        pipeline._BUILD_SLOTS.release()
    assert json.loads(json.dumps(pipeline.host_status()))["build_slots"] == 1
