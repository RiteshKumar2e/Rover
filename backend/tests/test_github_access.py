"""Multi-tenant GitHub access: each organization builds only what its own GitHub App installation grants.

GitHub itself is replaced by an in-process fake *at the HTTP layer*, so Rover's real client code runs
(scoped-token minting, /user/installations ownership proof, rate-limit and revocation handling). The fake
answers the way GitHub does: an installation token can only be minted for repositories the installation
covers (422 otherwise), and a user token only sees installations that user can access.
"""
from __future__ import annotations

import json
import time

import httpx
import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Deployment, GitHubInstallation, Notification, RepositoryConnection
from app.services import github as gh
from app.workers import pipeline
from tests.conftest import make_client, make_project, register, service_payload
from tests.test_pipeline import FakeDocker


gh_wrapper = gh._Client  # Rover's network-error wrapper, captured before tests replace it


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


class FakeGitHub:
    """Two GitHub accounts, each with the Rover app installed on selected repositories."""

    def __init__(self) -> None:
        now = time.time()
        self.installations = {
            100: {"account": {"login": "alice", "type": "User", "id": 1}, "repository_selection": "selected",
                  "created_at": _iso(now), "repos": {"alice/app": False, "alice/secret": True}},
            200: {"account": {"login": "bob-org", "type": "Organization", "id": 2}, "repository_selection": "all",
                  "created_at": _iso(now), "repos": {"bob-org/private-api": True}},
            300: {"account": {"login": "old", "type": "User", "id": 3}, "repository_selection": "all",
                  "created_at": _iso(now - 86400 * 30), "repos": {"old/legacy": False}},
        }
        self.user_codes = {"alice-code": [100], "bob-code": [200], "old-code": [300]}
        self.rate_limited = False
        self.tokens: dict[str, tuple[int, str | None]] = {}
        self.minted: list[tuple[int, str | None]] = []

    def _json(self, status: int, body, headers=None) -> httpx.Response:
        return httpx.Response(status, json=body, headers=headers or {})

    def handle(self, req: httpx.Request) -> httpx.Response:
        path, auth = req.url.path, req.headers.get("authorization", "")
        if self.rate_limited:
            return self._json(403, {"message": "API rate limit exceeded"},
                              {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 600)})
        if path == "/login/oauth/access_token":
            code = dict(httpx.QueryParams(req.content.decode()))["code"]
            if code not in self.user_codes:
                return self._json(200, {"error": "bad_verification_code", "error_description": "The code is invalid"})
            return self._json(200, {"access_token": f"user:{code}"})
        if path == "/user/installations":
            ids = self.user_codes.get(auth.removeprefix("Bearer user:"), [])
            return self._json(200, {"installations": [{"id": i} for i in ids if i in self.installations]})
        if path.startswith("/app/installations/"):
            assert auth == "Bearer app-jwt"
            parts = path.split("/")
            inst = self.installations.get(int(parts[3]))
            if inst is None:
                return self._json(404, {"message": "Not Found"})
            if len(parts) == 4:
                return self._json(200, {"id": int(parts[3]), **{k: v for k, v in inst.items() if k != "repos"}})
            body = json.loads(req.content or b"null") or {}
            repo = None
            if body.get("repositories"):
                repo = f"{inst['account']['login']}/{body['repositories'][0]}"
                if repo not in inst["repos"]:
                    return self._json(422, {"message": "There is at least one repository that does not exist or is not accessible to the parent installation."})
            token = f"ghs_{int(parts[3])}_{len(self.tokens)}"
            self.tokens[token] = (int(parts[3]), repo)
            self.minted.append((int(parts[3]), repo))
            return self._json(201, {"token": token})
        # installation-token calls
        inst_id, scoped = self.tokens.get(auth.removeprefix("token "), (None, None))
        if inst_id is None or inst_id not in self.installations:
            return self._json(401, {"message": "Bad credentials"})
        repos = self.installations[inst_id]["repos"]
        if path == "/installation/repositories":
            items = [{"full_name": n, "name": n.split("/")[1], "owner": {"login": n.split("/")[0]}, "private": p,
                      "default_branch": "main", "pushed_at": "2026-11-30T10:00:00Z"} for n, p in repos.items()]
            return self._json(200, {"total_count": len(items), "repositories": items})
        if path.startswith("/repos/"):
            name = "/".join(path.split("/")[2:4])
            if name not in repos or (scoped and scoped != name):
                return self._json(404, {"message": "Not Found"})
            if "/statuses/" in path:
                return self._json(201, {})
            return self._json(200, {"full_name": name, "private": repos[name], "default_branch": "main"})
        return self._json(404, {"message": "Not Found"})


@pytest.fixture
def github(monkeypatch):
    s = get_settings()
    for k, v in {"github_app_id": "1", "github_app_slug": "rover-test", "github_app_private_key": "k",
                 "github_webhook_secret": "whsec", "github_app_client_id": "Iv1.test",
                 "github_app_client_secret": "secret"}.items():
        monkeypatch.setattr(s, k, v)
    fake = FakeGitHub()
    transport = httpx.MockTransport(fake.handle)
    monkeypatch.setattr(gh, "app_jwt", lambda: "app-jwt")
    monkeypatch.setattr(gh, "_Client", lambda *a, **kw: httpx.Client(*a, transport=transport, **kw))
    return fake


def _tenant(email: str) -> dict:
    c = make_client()
    me = register(c, email)
    return {"client": c, "org_id": me["organizations"][0]["id"]}


def _connect(t: dict, installation_id: int, code: str | None) -> httpx.Response:
    state = t["client"].get(f"/api/github/status?org_id={t['org_id']}").json()["install_url"].split("state=")[1]
    q = {"installation_id": installation_id, "state": state, "setup_action": "install"}
    if code:
        q["code"] = code
    return t["client"].get("/api/github/setup", params=q, follow_redirects=False)


def _install_pk(t: dict, login: str) -> str:
    rows = t["client"].get(f"/api/orgs/{t['org_id']}/github/installations").json()
    return next(r["id"] for r in rows if r["account_login"] == login)


def _create(t: dict, inst_pk: str, repo: str, **kw) -> httpx.Response:
    p = make_project(t["client"], t["org_id"])
    return t["client"].post("/api/services", json=service_payload(
        p["id"], source={"type": "github_app", "installation_id": inst_pk, "repo_full_name": repo, "branch": "main"}, **kw))


@pytest.fixture
def tenants(client, github, jobs):
    a, b = _tenant("alice@example.com"), _tenant("bob@example.com")
    assert _connect(a, 100, "alice-code").status_code == 303
    assert _connect(b, 200, "bob-code").status_code == 303
    a["inst"], b["inst"] = _install_pk(a, "alice"), _install_pk(b, "bob-org")
    return a, b


# ---- connecting ---------------------------------------------------------------------------------------
def test_connect_records_account_selection_and_owner(tenants):
    a, b = tenants
    rows = a["client"].get(f"/api/orgs/{a['org_id']}/github/installations").json()
    assert [r["account_login"] for r in rows] == ["alice"]  # never bob's
    assert rows[0]["repository_selection"] == "selected" and rows[0]["manage_url"].endswith("/settings/installations/100")
    org_row = b["client"].get(f"/api/orgs/{b['org_id']}/github/installations").json()[0]
    assert org_row["account_type"] == "Organization" and "/organizations/bob-org/" in org_row["manage_url"]


def test_cannot_link_someone_elses_installation(tenants, github):
    a, _ = tenants
    # bob-org's installation is already linked to Bob's organization
    assert _connect(a, 200, "alice-code").status_code == 409
    # an unlinked installation Alice's GitHub user cannot see
    github.installations[400] = {**github.installations[200], "account": {"login": "carol", "type": "User", "id": 4}}
    assert _connect(a, 400, "alice-code").status_code == 403
    assert _connect(a, 400, None).status_code == 400  # App OAuth configured: the code is mandatory
    assert _connect(a, 400, "forged").status_code == 403


def test_without_app_oauth_only_fresh_installations_link(client, github, monkeypatch):
    monkeypatch.setattr(get_settings(), "github_app_client_id", "")
    t = _tenant("dora@example.com")
    assert _connect(t, 300, None).status_code == 403  # created 30 days before this connection attempt
    assert _connect(t, 100, None).status_code == 303  # created during it


def test_invalid_installation_id_rejected(client, github):
    t = _tenant("erin@example.com")
    assert _connect(t, 999999, "alice-code").status_code == 410
    assert t["client"].get(f"/api/orgs/{t['org_id']}/github/installations").json() == []


def test_setup_link_cannot_be_replayed_by_another_user(tenants, github):
    a, _ = tenants
    state = a["client"].get(f"/api/github/status?org_id={a['org_id']}").json()["install_url"].split("state=")[1]
    eve = _tenant("eve@example.com")
    r = eve["client"].get("/api/github/setup", params={"installation_id": 300, "state": state, "code": "old-code"},
                          follow_redirects=False)
    assert r.status_code == 400


def test_github_configure_redirect_without_state_refreshes(tenants, github):
    a, _ = tenants
    github.installations[100]["repository_selection"] = "all"
    r = a["client"].get("/api/github/setup", params={"installation_id": 100, "setup_action": "update"},
                        follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/dashboard/integrations?github=updated")
    assert a["client"].get(f"/api/orgs/{a['org_id']}/github/installations").json()[0]["repository_selection"] == "all"
    outsider = _tenant("mallory@example.com")  # not a member of Alice's organization
    assert outsider["client"].get("/api/github/setup", params={"installation_id": 100, "setup_action": "update"},
                                  follow_redirects=False).status_code == 404


# ---- listing and creating ---------------------------------------------------------------------------
def test_repo_list_is_per_tenant(tenants):
    a, b = tenants
    names = {r["full_name"] for r in a["client"].get(f"/api/github/installations/{a['inst']}/repos").json()}
    assert names == {"alice/app", "alice/secret"}
    assert a["client"].get(f"/api/github/installations/{b['inst']}/repos").status_code == 404
    assert a["client"].get(f"/api/github/installations/{b['inst']}/branches", params={"repo": "bob-org/private-api"}).status_code == 404


def test_each_tenant_deploys_its_own_repo_without_trusted_repos(tenants, jobs, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_repos", "someone-else")  # ignored under the default policy
    a, b = tenants
    ra = _create(a, a["inst"], "alice/app")
    rb = _create(b, b["inst"], "bob-org/private-api")
    assert ra.status_code == 201 and rb.status_code == 201, (ra.text, rb.text)
    assert ra.json()["deployment"]["status"] == "queued" and rb.json()["deployment"]["status"] == "queued"


def test_tenant_cannot_build_another_tenants_private_repo(tenants):
    a, b = tenants
    via_own = _create(a, a["inst"], "bob-org/private-api")  # GitHub refuses a token for it: 403
    assert via_own.status_code == 403 and "no access to bob-org/private-api" in via_own.json()["detail"]
    via_theirs = _create(a, b["inst"], "bob-org/private-api")  # installation row of another org: 404
    assert via_theirs.status_code == 404
    with SessionLocal() as db:
        assert db.query(RepositoryConnection).filter_by(repo_full_name="bob-org/private-api").count() == 0


def test_repo_name_must_be_owner_slash_repo(tenants):
    a, _ = tenants
    for bad in ("alice/../bob-org/x", "alice", "alice/app/extra", "a b/c"):
        assert _create(a, a["inst"], bad).status_code == 422


def test_rate_limit_is_reported(tenants, github):
    a, _ = tenants
    github.rate_limited = True
    r = a["client"].get(f"/api/github/installations/{a['inst']}/repos")
    assert r.status_code == 429 and "rate limit" in r.json()["detail"]


def test_github_unreachable_is_reported(tenants, monkeypatch):
    a, _ = tenants

    def down(req):
        raise httpx.ConnectError("boom", request=req)

    monkeypatch.setattr(gh, "_Client", lambda *a_, **kw: gh_wrapper(*a_, transport=httpx.MockTransport(down), **kw))
    r = a["client"].get(f"/api/github/installations/{a['inst']}/repos")
    assert r.status_code == 502 and "Could not reach GitHub" in r.json()["detail"]


# ---- builds -----------------------------------------------------------------------------------------
@pytest.fixture
def docker(monkeypatch):
    fake = FakeDocker()
    monkeypatch.setattr(pipeline, "RUNNER", fake)
    monkeypatch.setattr(pipeline, "http_health", lambda host, port, path: (True, "HTTP 200"))
    monkeypatch.setattr(get_settings(), "health_check_timeout_seconds", 3)
    return fake


def test_build_uses_a_token_scoped_to_the_one_repository(tenants, github, docker):
    a, _ = tenants
    dep = _create(a, a["inst"], "alice/app").json()["deployment"]["id"]
    github.minted.clear()
    assert pipeline.build_and_deploy(dep) == "live"
    assert (100, "alice/app") in github.minted  # clone token: one repository, read-only
    clone = next(c for c in docker.calls if "clone" in c)
    assert not any("ghs_" in part and "@" in part for part in clone)  # never embedded in the clone URL
    assert "https://github.com/alice/app.git" in clone


def test_removed_repo_access_stops_the_next_build(tenants, github, docker):
    a, _ = tenants
    svc = _create(a, a["inst"], "alice/app").json()
    assert pipeline.build_and_deploy(svc["deployment"]["id"]) == "live"
    del github.installations[100]["repos"]["alice/app"]  # owner removes the repo from the installation
    dep = a["client"].post(f"/api/services/{svc['id']}/deploys", json={}).json()["id"]
    clones_before = sum("clone" in c for c in docker.calls)
    assert pipeline.build_and_deploy(dep) == "failed"
    assert sum("clone" in c for c in docker.calls) == clones_before  # refused before cloning
    with SessionLocal() as db:
        d = db.get(Deployment, dep)
        assert "no access to alice/app" in (d.error_message or "")


def test_uninstall_pauses_deploys_and_reconnect_restores(tenants, github, jobs):
    a, _ = tenants
    svc = _create(a, a["inst"], "alice/app").json()
    body = json.dumps({"action": "deleted", "installation": {"id": 100}}).encode()
    r = make_client().post("/api/github/webhook", content=body, headers={
        "x-github-event": "installation", "x-hub-signature-256": _sign(body)})
    assert r.status_code == 202
    assert a["client"].get(f"/api/orgs/{a['org_id']}/github/installations").json() == []
    refused = a["client"].post(f"/api/services/{svc['id']}/deploys", json={})
    assert refused.status_code == 409 and "GitHub connection was removed" in refused.json()["detail"]
    with SessionLocal() as db:
        assert db.query(Notification).filter_by(kind="github.disconnected").count() >= 1
    assert _connect(a, 100, "alice-code").status_code == 303  # installed again
    assert a["client"].post(f"/api/services/{svc['id']}/deploys", json={}).status_code == 201


def test_repositories_removed_webhook_notifies(tenants, github):
    a, _ = tenants
    _create(a, a["inst"], "alice/app")
    body = json.dumps({"action": "removed", "installation": {"id": 100, "repository_selection": "selected"},
                       "repositories_removed": [{"full_name": "alice/app"}]}).encode()
    r = make_client().post("/api/github/webhook", content=body, headers={
        "x-github-event": "installation_repositories", "x-hub-signature-256": _sign(body)})
    assert r.status_code == 202
    with SessionLocal() as db:
        n = db.query(Notification).filter_by(kind="github.repo_removed").first()
        assert n is not None and "alice/app" in n.body


def test_disconnect_requires_admin_of_that_org(tenants):
    a, b = tenants
    assert b["client"].delete(f"/api/github/installations/{a['inst']}").status_code == 404
    assert a["client"].delete(f"/api/github/installations/{a['inst']}").status_code == 204
    with SessionLocal() as db:
        assert db.query(GitHubInstallation).filter_by(installation_id=100).count() == 0


def test_unauthenticated_and_outsiders_cannot_deploy(tenants):
    a, _ = tenants
    svc = _create(a, a["inst"], "alice/app").json()
    assert make_client().post(f"/api/services/{svc['id']}/deploys", json={}).status_code == 401
    outsider = _tenant("oscar@example.com")
    assert outsider["client"].post(f"/api/services/{svc['id']}/deploys", json={}).status_code == 404


# ---- operator policy --------------------------------------------------------------------------------
def test_allowlist_policy_is_opt_in(tenants, monkeypatch):
    a, _ = tenants
    s = get_settings()
    monkeypatch.setattr(s, "repository_policy", "allowlist")
    monkeypatch.setattr(s, "trusted_repos", "bob-org")
    refused = _create(a, a["inst"], "alice/app")
    assert refused.status_code == 403 and "repository policy" in refused.json()["detail"]
    assert "TRUSTED_REPOS" not in refused.json()["detail"]
    monkeypatch.setattr(s, "trusted_repos", "alice")
    assert _create(a, a["inst"], "alice/app").status_code == 201
    monkeypatch.setattr(s, "trusted_repos", "alice")
    assert _create(a, a["inst"], "bob-org/private-api").status_code == 403  # allowlist never grants access


def _sign(body: bytes) -> str:
    import hashlib
    import hmac

    return "sha256=" + hmac.new(b"whsec", body, hashlib.sha256).hexdigest()
