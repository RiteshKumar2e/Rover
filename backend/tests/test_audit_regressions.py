"""Security and reliability regressions from the 2026-12 audit (see ROVER_SECURITY_REPORT.md).

1. Tenant isolation sweep: every API route with a path parameter is called by an outsider with the IDs of
   another organization's real resources. None may succeed or leak data, and nothing may change.
2. GitHub push webhooks: a redelivered (or replayed) push never starts a second build of the same commit.
"""
from __future__ import annotations

import json

import pytest

from app.core.db import SessionLocal
from app.main import app
from app.models import Deployment, Domain, Project, Service
from app.services import state_machine as sm
from tests.conftest import make_client, make_project
from tests.test_github_access import _create, _sign, github, tenants  # noqa: F401 - fixtures

# A body that passes validation of every write endpoint, so authorization (not a 422) decides the answer.
GENERIC_BODY = {"name": "pwned", "description": "pwned", "key": "PWNED", "value": "x", "is_secret": False,
                "hostname": "pwned-by-outsider.example.com", "fields": ["build_command"], "auto_deploy": False,
                "title": "pwned", "content": "pwned"}

SECRET_VALUE = "alice-only-secret-value"


def _routes():
    for r in app.routes:
        path = getattr(r, "path", "")
        if "{" not in path or "/oauth/" in path or path.startswith("/api/regions/"):
            continue  # OAuth start/callback and region availability are public by design
        methods = sorted(getattr(r, "methods", None) or ["WS"])
        for m in methods:
            if m in ("HEAD", "OPTIONS"):
                continue
            yield m, path


@pytest.fixture
def alice_world(tenants):  # noqa: F811
    a, b = tenants
    r = _create(a, a["inst"], "alice/app")
    assert r.status_code == 201, r.text
    svc = r.json()
    sid = svc["id"]
    assert a["client"].put(f"/api/services/{sid}/env", json={"key": "ALICE_KEY", "value": SECRET_VALUE,
                                                               "is_secret": True}).status_code == 200
    d = a["client"].post(f"/api/services/{sid}/domains", json={"hostname": "alice-app.example.com"})
    convo = a["client"].post("/api/assistant/conversations", json={})
    assert convo.status_code == 201, convo.text
    assert d.status_code in (200, 201), d.text
    with SessionLocal() as db:
        dep = db.query(Deployment).filter_by(service_id=sid).first()
        domain = db.query(Domain).filter_by(service_id=sid, kind="custom").first()
        project_id = db.get(Service, sid).project_id
        from app.models import ContactMessage, OrganizationMember
        alice_id = db.query(OrganizationMember).filter_by(organization_id=a["org_id"]).first().user_id
        msg = ContactMessage(name="Alice", email="alice@example.com", topic="support", message="alice/app help")
        db.add(msg)
        db.commit()
        message_id = msg.id
    ids = {"org_id": a["org_id"], "project_id": project_id, "service_id": sid, "deployment_id": dep.id,
           "key": "ALICE_KEY", "domain_id": domain.id, "installation_pk": a["inst"],
           "region_id": "local", "slug": "free", "user_id": alice_id, "message_id": message_id,
           "conversation_id": convo.json()["id"]}
    return a, b, ids


def test_outsider_cannot_read_or_change_any_resource_of_another_org(alice_world):
    a, b, ids = alice_world
    outsider = b["client"]
    failures = []
    for method, path in _routes():
        url = path
        for k, v in ids.items():
            url = url.replace("{" + k + "}", str(v))
        if "{" in url:
            failures.append(f"unfilled placeholder {method} {path}")
            continue
        query = {"repo": "alice/app", "branch": "main", "q": "a"}
        if method == "WS":
            try:
                with outsider.websocket_connect(url) as ws:
                    ws.receive_text()
                failures.append(f"WS {url} accepted an outsider")
            except Exception:  # noqa: BLE001 - closed/denied is the expected outcome
                pass
            continue
        resp = outsider.request(method, url, params=query, json=GENERIC_BODY if method in ("POST", "PUT", "PATCH") else None)
        if resp.status_code < 400 or SECRET_VALUE in resp.text or "alice/app" in resp.text:
            failures.append(f"{method} {url} -> {resp.status_code} {resp.text[:160]}")
        elif resp.status_code not in (401, 403, 404):
            failures.append(f"{method} {url} -> unexpected {resp.status_code} (should be 403/404) {resp.text[:120]}")
    assert not failures, "\n".join(failures)

    # Nothing of Alice's changed.
    sid = ids["service_id"]
    with SessionLocal() as db:
        svc = db.get(Service, sid)
        assert svc.name != "pwned" and svc.deleted_at is None
        assert db.get(Project, ids["project_id"]).deleted_at is None
        assert db.get(Domain, ids["domain_id"]).deleted_at is None
        assert db.query(Domain).filter_by(hostname=GENERIC_BODY["hostname"]).count() == 0
        from app.models import AssistantConversation, AssistantMessage
        assert db.get(AssistantConversation, ids["conversation_id"]).title != "pwned"
        assert db.query(AssistantMessage).filter_by(conversation_id=ids["conversation_id"]).count() == 0
    env = a["client"].get(f"/api/services/{sid}/env").json()
    assert "PWNED" not in [e["key"] for e in env] and "ALICE_KEY" in [e["key"] for e in env]


def test_unauthenticated_client_gets_401_on_every_tenant_route(alice_world):
    _, _, ids = alice_world
    anon = make_client()
    bad = []
    for method, path in _routes():
        if method == "WS":
            continue
        url = path
        for k, v in ids.items():
            url = url.replace("{" + k + "}", str(v))
        r = anon.request(method, url, json=GENERIC_BODY if method in ("POST", "PUT", "PATCH") else None)
        if r.status_code not in (401, 403):
            bad.append(f"{method} {url} -> {r.status_code}")
    assert not bad, "\n".join(bad)


# ---- webhook idempotency ------------------------------------------------------------------------------------
def _push(sha: str, delivery: str) -> dict:
    body = json.dumps({"ref": "refs/heads/main", "after": sha, "repository": {"full_name": "alice/app"},
                       "installation": {"id": 100}, "head_commit": {"message": "change"}}).encode()
    r = make_client().post("/api/github/webhook", content=body, headers={
        "x-github-event": "push", "x-hub-signature-256": _sign(body), "x-github-delivery": delivery})
    assert r.status_code == 202, r.text
    return r.json()


def test_redelivered_push_does_not_build_the_same_commit_twice(tenants, jobs):  # noqa: F811
    a, _ = tenants
    sid = _create(a, a["inst"], "alice/app").json()["id"]
    sha = "a" * 40
    first = _push(sha, "delivery-1")
    assert len(first["deployments"]) == 1
    # The first build is running when GitHub redelivers the same event (timeout on its side, or a replay).
    with SessionLocal() as db:
        dep = db.get(Deployment, first["deployments"][0])
        dep.status = sm.BUILDING
        db.commit()
    again = _push(sha, "delivery-1-redelivered")
    assert again["deployments"] == [], again
    with SessionLocal() as db:
        building = db.query(Deployment).filter_by(service_id=sid, commit_sha=sha).count()
    assert building == 1
    # A new commit still deploys.
    assert len(_push("b" * 40, "delivery-2")["deployments"]) == 1


def test_push_of_the_commit_already_live_is_ignored(tenants, jobs):  # noqa: F811
    a, _ = tenants
    sid = _create(a, a["inst"], "alice/app").json()["id"]
    sha = "c" * 40
    dep_id = _push(sha, "d-1")["deployments"][0]
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        dep.status = sm.LIVE
        db.get(Service, sid).current_deployment_id = dep_id
        db.commit()
    assert _push(sha, "d-1-replayed")["deployments"] == []


def test_webhook_rejects_bad_and_missing_signatures(tenants):  # noqa: F811
    body = json.dumps({"ref": "refs/heads/main", "after": "d" * 40, "repository": {"full_name": "alice/app"},
                       "installation": {"id": 100}}).encode()
    c = make_client()
    for sig in (None, "sha256=" + "0" * 64, "sha1=abc", _sign(body + b" ")):
        headers = {"x-github-event": "push"}
        if sig:
            headers["x-hub-signature-256"] = sig
        assert c.post("/api/github/webhook", content=body, headers=headers).status_code == 401


def test_member_can_not_reach_admin_platform_routes(user):
    c = user["client"]
    make_project(c, user["org_id"])
    for method, url in (("PATCH", "/api/admin/regions/local"), ("PATCH", "/api/admin/plans/free"),
                        ("PUT", "/api/admin/plans/free/entitlements"), ("GET", "/api/admin/regions")):
        assert c.request(method, url, json={"enabled": False}).status_code == 403, url


# ---- request size limits (audit F7) -------------------------------------------------------------------------
def test_oversized_bodies_are_refused_before_the_app_reads_them(client):
    big = b"x" * (1024 * 1024 + 1)
    r = client.post("/api/auth/login", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413
    # Chunked upload without Content-Length is counted while streaming.
    def chunks():
        for _ in range(3):
            yield b"y" * (512 * 1024)
    r = client.post("/api/auth/login", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413
    # The unauthenticated webhook gets GitHub's own cap (25 MB), not unlimited.
    r = client.post("/api/github/webhook", content=b"z" * (25 * 1024 * 1024 + 1))
    assert r.status_code == 413
    # Normal requests are untouched.
    assert client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x" * 12}).status_code in (400, 401, 422)


def test_malformed_json_is_a_clean_422(client):
    r = client.post("/api/auth/login", content=b'{"email": "a@b.c", "password": ', headers={"content-type": "application/json"})
    assert r.status_code == 422


# ---- log stream authorization is re-checked (audit F8) ------------------------------------------------------
def test_open_log_stream_closes_after_logout(user, jobs, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    from app.api.routes import services as services_routes
    from tests.conftest import service_payload

    c = user["client"]
    p = make_project(c, user["org_id"])
    sid = c.post("/api/services", json=service_payload(p["id"])).json()["id"]
    monkeypatch.setattr(services_routes, "WS_REAUTH_SECONDS", 0)
    with c.websocket_connect(f"/api/services/{sid}/logs/ws?stream=deploy") as ws:
        assert c.post("/api/auth/logout").status_code == 204  # same cookie: session revoked server-side
        with pytest.raises(WebSocketDisconnect) as exc:
            for _ in range(5):
                ws.receive_json()
        assert exc.value.code == 4401


def test_log_stream_delivers_lines_with_timestamps(user, jobs):
    """Regression: send_json can't encode datetime; the stream crashed on the first real log line."""
    from app.models import LogLine
    from tests.conftest import service_payload

    c = user["client"]
    p = make_project(c, user["org_id"])
    sid = c.post("/api/services", json=service_payload(p["id"])).json()["id"]
    with SessionLocal() as db:
        db.add(LogLine(service_id=sid, stream="build", level="info", message="Step 1/3"))
        db.commit()
    with c.websocket_connect(f"/api/services/{sid}/logs/ws?stream=build") as ws:
        msg = ws.receive_json()
    assert msg["type"] == "lines" and msg["lines"][0]["message"] == "Step 1/3"
    assert isinstance(msg["lines"][0]["ts"], str) and msg["lines"][0]["ts"][:2] == "20"


def test_log_stream_refuses_foreign_origin_and_outsiders(alice_world):
    from starlette.websockets import WebSocketDisconnect

    a, b, ids = alice_world
    url = f"/api/services/{ids['service_id']}/logs/ws?stream=deploy"
    for client, headers in ((a["client"], {"origin": "https://evil.example"}), (b["client"], {})):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(url, headers=headers) as ws:
                ws.receive_json()


# ---- custom domain squatting (audit F12) ---------------------------------------------------------------------
def test_unverified_domain_claim_of_another_org_expires(tenants):  # noqa: F811
    from datetime import timedelta

    from app.models.base import utcnow

    a, b = tenants
    sa = _create(a, a["inst"], "alice/app").json()["id"]
    sb = _create(b, b["inst"], "bob-org/private-api").json()["id"]
    squat = b["client"].post(f"/api/services/{sb}/domains", json={"hostname": "shop.alice-company.com"})
    assert squat.status_code == 201
    # Fresh claim: still blocks (the claimant may be about to add the TXT record).
    assert a["client"].post(f"/api/services/{sa}/domains", json={"hostname": "shop.alice-company.com"}).status_code == 409
    with SessionLocal() as db:
        d = db.get(Domain, squat.json()["id"])
        d.created_at = utcnow() - timedelta(hours=25)
        db.commit()
    taken = a["client"].post(f"/api/services/{sa}/domains", json={"hostname": "shop.alice-company.com"})
    assert taken.status_code == 201, taken.text


def test_verified_domain_is_never_released(tenants):  # noqa: F811
    from datetime import timedelta

    from app.models.base import utcnow

    a, b = tenants
    sa = _create(a, a["inst"], "alice/app").json()["id"]
    sb = _create(b, b["inst"], "bob-org/private-api").json()["id"]
    did = b["client"].post(f"/api/services/{sb}/domains", json={"hostname": "api.bob-company.com"}).json()["id"]
    with SessionLocal() as db:
        d = db.get(Domain, did)
        d.created_at, d.verified_at = utcnow() - timedelta(days=30), utcnow()
        db.commit()
    assert a["client"].post(f"/api/services/{sa}/domains", json={"hostname": "api.bob-company.com"}).status_code == 409


def test_password_guessing_is_capped_per_account_across_ips(client, monkeypatch):
    """S2: 20 attempts per account per 15 minutes, whatever the source IP; the right password is refused
    once the cap is reached, other accounts are unaffected."""
    from app.api.routes import auth as auth_routes
    from tests.conftest import TEST_PASSWORD, register

    register(client, "victim@example.com")
    register(client, "bystander@example.com")
    client.cookies.clear()
    monkeypatch.setattr(auth_routes, "LOGIN_MAX_ATTEMPTS_PER_ACCOUNT", 3)
    ips = iter(f"203.0.113.{i}" for i in range(1, 100))
    monkeypatch.setattr(auth_routes, "client_ip", lambda request: next(ips))
    monkeypatch.setattr("app.security.ratelimit.client_ip", lambda request: next(ips))
    for _ in range(3):
        assert client.post("/api/auth/login", json={"email": "victim@example.com", "password": "wrong-pass-1"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "Victim@example.com", "password": TEST_PASSWORD})
    assert r.status_code == 429
    assert client.post("/api/auth/login", json={"email": "bystander@example.com", "password": TEST_PASSWORD}).status_code == 200


def test_worker_writes_and_removes_the_www_redirect(tmp_path, monkeypatch):
    """www.<domain> got Traefik's bare 404; the worker now writes a redirect route from PLATFORM_REDIRECTS."""
    from app.core.config import get_settings
    from app.workers import pipeline

    s = get_settings()
    monkeypatch.setattr(s, "traefik_routes_dir", str(tmp_path))
    monkeypatch.setattr(s, "platform_redirects", "www.example.com=https://rover.example.com, bad")
    assert pipeline.write_platform_redirects() == 1
    text = (tmp_path / pipeline.PLATFORM_REDIRECTS_FILE).read_text()
    assert "Host(`www.example.com`)" in text and "https://rover.example.com${1}" in text
    monkeypatch.setattr(s, "platform_redirects", "")
    assert pipeline.write_platform_redirects() == 0
    assert not (tmp_path / pipeline.PLATFORM_REDIRECTS_FILE).exists()


def test_github_app_display_name_is_turned_into_its_install_slug():
    from app.core.config import Settings

    assert Settings._app_slug("Rover Deploy") == "rover-deploy"
    assert Settings._app_slug("rover-local-riteshkumar2e") == "rover-local-riteshkumar2e"
    assert Settings._app_slug("") == ""
