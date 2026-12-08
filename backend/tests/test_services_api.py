import hashlib
import hmac
import json

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Deployment, EnvironmentVariable
from app.services import state_machine as sm
from app.workers import queue
from tests.conftest import make_client, make_project, register, service_payload


def test_create_service_queues_deployment(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    r = c.post("/api/services", json=service_payload(p["id"]))
    assert r.status_code == 201, r.text
    svc = r.json()
    assert svc["slug"] == "api-server"
    assert svc["url"] == "http://api-server.onrover.test"
    assert svc["status"] == "deploying"
    assert svc["deployment"]["status"] == "queued"
    assert jobs[0][0] == "build_and_deploy"
    assert jobs[0][1]["deployment_id"] == svc["deployment"]["id"]
    # slug uniqueness
    again = c.post("/api/services", json=service_payload(p["id"], deploy_now=False)).json()
    assert again["slug"] == "api-server-2"


def test_secret_env_values_never_returned(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    env = {e["key"]: e for e in c.get(f"/api/services/{svc['id']}/env").json()}
    assert env["DATABASE_URL"]["value"] is None
    assert env["LOG_LEVEL"]["value"] == "debug"
    assert "secret-value" not in c.get(f"/api/services/{svc['id']}/env").text
    with SessionLocal() as db:
        stored = [e.value_encrypted for e in db.query(EnvironmentVariable)]
        assert all("secret-value" not in v for v in stored)  # encrypted at rest


def test_env_validation(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"], deploy_now=False)).json()
    assert c.put(f"/api/services/{svc['id']}/env", json={"key": "1BAD", "value": "x"}).status_code == 422
    assert c.put(f"/api/services/{svc['id']}/env", json={"key": "PORT", "value": "1"}).status_code == 422
    assert c.put(f"/api/services/{svc['id']}/env", json={"key": "A", "value": "x\ny"}).status_code == 422
    ok = c.put(f"/api/services/{svc['id']}/env", json={"key": "API_KEY", "value": "abc", "is_secret": True})
    assert ok.status_code == 200 and ok.json()["value"] is None


def test_ssrf_and_bad_sources_rejected(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    for url in ("http://github.com/a/b", "https://169.254.169.254/a/b", "https://internal.corp/a/b",
                "https://user:pw@github.com/a/b", "https://github.com:8443/a/b", "file:///etc/passwd"):
        body = service_payload(p["id"], source={"type": "public_git", "repo_url": url, "branch": "main"})
        assert c.post("/api/services", json=body).status_code == 422, url


def test_commands_must_be_single_line(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    body = service_payload(p["id"], build_command="npm ci\nRUN curl evil")
    assert c.post("/api/services", json=body).status_code == 422
    body = service_payload(p["id"], root_directory="../../etc")
    assert c.post("/api/services", json=body).status_code == 422


def test_deploy_requires_verified_email(client, jobs):
    me = register(client, verify=False)
    p = make_project(client, me["organizations"][0]["id"])
    assert client.post("/api/services", json=service_payload(p["id"])).status_code == 403
    svc = client.post("/api/services", json=service_payload(p["id"], deploy_now=False)).json()
    assert client.post(f"/api/services/{svc['id']}/deploys", json={}).status_code == 403


def test_queue_unavailable_fails_honestly(user, monkeypatch):
    def boom(job, **kw):
        raise queue.QueueUnavailable("Job queue unavailable (ConnectionRefusedError)")
    monkeypatch.setattr(queue, "ENQUEUE", boom)
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    dep = c.get(f"/api/deploys/{svc['deployment']['id']}").json()
    assert dep["status"] == "failed"
    # A hand-off failure is reported as exactly that, never as a build failure.
    assert dep["failure_stage"] == "handoff" and dep["build_started"] is False
    assert dep["build_status"] == "skipped"
    assert dep["error_message"].startswith("The build did not start.")
    assert "ConnectionRefusedError" in dep["error_message"]
    assert c.get(f"/api/services/{svc['id']}").json()["status"] == "failed"
    # The Logs tab is not empty: the deploy stream explains why nothing was built.
    lines = c.get(f"/api/services/{svc['id']}/logs?stream=deploy&deployment_id={dep['id']}").json()
    assert len(lines) == 1 and lines[0]["level"] == "error"
    assert "could not submit the deployment to its build worker" in lines[0]["message"]
    assert c.get(f"/api/services/{svc['id']}/logs?stream=build&deployment_id={dep['id']}").json() == []


def test_cancel_queued_deployment(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    r = c.post(f"/api/deploys/{svc['deployment']['id']}/cancel")
    assert r.json()["status"] == "cancelled"
    assert c.post(f"/api/deploys/{svc['deployment']['id']}/cancel").status_code == 409


def test_rollback_requires_successful_image(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    first = svc["deployment"]["id"]
    assert c.post(f"/api/deploys/{first}/rollback").status_code == 409
    with SessionLocal() as db:  # simulate the worker finishing the first deploy
        d = db.get(Deployment, first)
        for t in (sm.PREPARING, sm.BUILDING, sm.DEPLOYING, sm.LIVE, sm.SUPERSEDED):
            sm.transition(db, d, t)
        d.image_ref = "rover/api-server:abc"
        db.commit()
    r = c.post(f"/api/deploys/{first}/rollback")
    assert r.status_code == 201
    assert r.json()["trigger"] == "rollback" and r.json()["image_ref"] == "rover/api-server:abc"
    assert r.json()["build_status"] == "skipped"


def test_service_actions_validate_state(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    assert c.post(f"/api/services/{svc['id']}/restart").status_code == 409  # never deployed


def test_quota_limits_from_plan_table(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    from app.models import Plan, PlanEntitlement
    with SessionLocal() as db:
        plan = db.query(Plan).filter_by(slug="free").one()
        db.query(PlanEntitlement).filter_by(plan_id=plan.id, key="services").one().value = 1
        db.commit()
    assert c.post("/api/services", json=service_payload(p["id"], deploy_now=False)).status_code == 201
    r = c.post("/api/services", json=service_payload(p["id"], deploy_now=False))
    assert r.status_code == 402 and "Services limit" in r.json()["detail"]


def test_project_crud(user):
    c = user["client"]
    p = make_project(c, user["org_id"], "Alpha")
    assert c.patch(f"/api/projects/{p['id']}", json={"name": "Beta"}).json()["name"] == "Beta"
    assert [x["name"] for x in c.get(f"/api/orgs/{user['org_id']}/projects").json()] == ["Beta"]
    assert c.delete(f"/api/projects/{p['id']}").status_code == 400  # no confirmation
    assert c.delete(f"/api/projects/{p['id']}", params={"confirm": "beta"}).status_code == 400  # not exact
    assert c.delete(f"/api/projects/{p['id']}", params={"confirm": "Beta"}).status_code == 204
    assert c.get(f"/api/projects/{p['id']}").status_code == 404


def test_project_with_services_cannot_be_deleted(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    c.post("/api/services", json=service_payload(p["id"], deploy_now=False))
    r = c.delete(f"/api/projects/{p['id']}", params={"confirm": p["name"]})
    assert r.status_code == 409
    assert "API Server" in r.json()["detail"] and "1 service" in r.json()["detail"]


def test_overview_reports_real_counts(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    c.post("/api/services", json=service_payload(p["id"]))
    ov = c.get(f"/api/orgs/{user['org_id']}/overview").json()
    assert ov["services"] == {"total": 1, "live": 0}
    assert ov["deployments"]["total"] == 1
    bandwidth = next(u for u in ov["usage"] if u["key"] == "bandwidth_gb")
    assert bandwidth["used"] == 0 and bandwidth["state"] == "ok"  # metered from Traefik, nothing served yet


def test_clear_all_notifications_deletes_only_your_own(user):
    from tests.conftest import make_client, register
    from app.core.db import SessionLocal
    from app.models import Notification
    other = register(make_client(), email="bob@example.com")
    with SessionLocal() as db:
        for uid in (user["me"]["user"]["id"], user["me"]["user"]["id"], other["user"]["id"]):
            db.add(Notification(user_id=uid, kind="deploy", title="api: deploy succeeded"))
        db.commit()
    c = user["client"]
    assert len(c.get("/api/notifications").json()) == 2
    assert c.delete("/api/notifications").status_code == 204
    assert c.get("/api/notifications").json() == []
    with SessionLocal() as db:
        assert db.query(Notification).filter_by(user_id=other["user"]["id"]).count() == 1


def test_bandwidth_is_not_measured_without_metering(user, jobs, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "meter_bandwidth", False)
    ov = user["client"].get(f"/api/orgs/{user['org_id']}/overview").json()
    bandwidth = next(u for u in ov["usage"] if u["key"] == "bandwidth_gb")
    assert bandwidth["state"] == "not_measured"  # not fabricated


def test_deleted_service_drops_out_of_deploy_counts(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    keep = c.post("/api/services", json=service_payload(p["id"], name="keep")).json()
    gone = c.post("/api/services", json=service_payload(p["id"], name="gone")).json()
    with SessionLocal() as db:
        db.get(Deployment, gone["deployment"]["id"]).status = "failed"
        db.commit()
    ov = c.get(f"/api/orgs/{user['org_id']}/overview").json()
    assert ov["deployments"]["total"] == 2 and ov["deployments"]["failed_this_period"] == 1
    assert c.delete(f"/api/services/{gone['id']}").status_code == 204
    ov = c.get(f"/api/orgs/{user['org_id']}/overview").json()
    assert ov["deployments"] == {"total": 1, "failed_this_period": 0}
    assert [d["service_id"] for d in ov["recent_deployments"]] == [keep["id"]]
    listed = c.get(f"/api/orgs/{user['org_id']}/deploys").json()
    assert [d["service_id"] for d in listed] == [keep["id"]]
    with SessionLocal() as db:  # history is kept, only hidden
        assert db.get(Deployment, gone["deployment"]["id"]) is not None


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_webhook_rejects_bad_signature(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "github_webhook_secret", "whsec")
    body = json.dumps({"zen": "hi"}).encode()
    r = client.post("/api/github/webhook", content=body, headers={"x-github-event": "ping",
                                                                   "x-hub-signature-256": "sha256=deadbeef"})
    assert r.status_code == 401
    ok = client.post("/api/github/webhook", content=body, headers={"x-github-event": "ping",
                                                                    "x-hub-signature-256": _sign(body, "whsec")})
    assert ok.status_code == 202


def test_push_webhook_auto_deploys(user, jobs, monkeypatch):
    from app.services import repo_access

    monkeypatch.setattr(repo_access, "VERIFY", lambda inst, name: {"full_name": name, "private": False})
    s = get_settings()
    for k, v in {"github_app_id": "1", "github_app_private_key": "k", "github_webhook_secret": "whsec"}.items():
        monkeypatch.setattr(s, k, v)
    from app.models import GitHubInstallation
    with SessionLocal() as db:
        inst = GitHubInstallation(organization_id=user["org_id"], installation_id=42, account_login="acme")
        db.add(inst)
        db.commit()
        inst_id = inst.id
    c = user["client"]
    p = make_project(c, user["org_id"])
    body = service_payload(p["id"], deploy_now=False,
                           source={"type": "github_app", "installation_id": inst_id, "repo_full_name": "acme/api",
                                   "branch": "main"})
    svc = c.post("/api/services", json=body).json()
    push = json.dumps({"ref": "refs/heads/main", "after": "a" * 40, "installation": {"id": 42},
                       "repository": {"full_name": "acme/api"}, "head_commit": {"message": "Fix bug\n\nbody"}}).encode()
    r = make_client().post("/api/github/webhook", content=push,
                           headers={"x-github-event": "push", "x-hub-signature-256": _sign(push, "whsec")})
    assert r.status_code == 202 and len(r.json()["deployments"]) == 1
    dep = c.get(f"/api/services/{svc['id']}/deploys").json()[0]
    assert dep["trigger"] == "git_push" and dep["commit_sha"] == "a" * 40 and dep["commit_message"] == "Fix bug"
    other_branch = json.dumps({"ref": "refs/heads/dev", "after": "b" * 40, "installation": {"id": 42},
                               "repository": {"full_name": "acme/api"}}).encode()
    r = make_client().post("/api/github/webhook", content=other_branch,
                           headers={"x-github-event": "push", "x-hub-signature-256": _sign(other_branch, "whsec")})
    assert r.json()["deployments"] == []


def test_github_status_reports_missing_credentials(user):
    r = user["client"].get("/api/github/status").json()
    assert r["configured"] is False
    assert "GITHUB_APP_ID" in r["missing"]


def test_logs_endpoint_filters(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    from app.workers.logsink import LogSink
    sink = LogSink(svc["id"], svc["deployment"]["id"], "build", secrets=["postgres://secret-value"])
    sink("Installing dependencies")
    sink("npm ERR! connect to postgres://secret-value failed")
    sink.flush()
    lines = c.get(f"/api/services/{svc['id']}/logs", params={"stream": "build"}).json()
    assert [ln["level"] for ln in lines] == ["info", "error"]
    assert "secret-value" not in lines[1]["message"] and "********" in lines[1]["message"]
    only_err = c.get(f"/api/services/{svc['id']}/logs", params={"stream": "build", "level": "error"}).json()
    assert len(only_err) == 1
    dl = c.get(f"/api/services/{svc['id']}/logs/download", params={"stream": "build"})
    assert "attachment" in dl.headers["content-disposition"] and "[ERROR]" in dl.text


def test_service_activity_merges_deploy_events_and_audits(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    assert c.put(f"/api/services/{svc['id']}/env", json={"key": "FEATURE_X", "value": "1"}).status_code == 200
    assert c.patch(f"/api/services/{svc['id']}", json={"start_command": "node a.js"}).status_code == 200
    items = c.get(f"/api/services/{svc['id']}/activity").json()
    actions = [i["action"] for i in items]
    assert "service.created" in actions and "service.updated" in actions and "deploy.queued" in actions
    env = next(i for i in items if i["action"] == "env.set")
    assert env["detail"] == "FEATURE_X" and env["actor"] == "ada@example.com" and env["title"] == "Environment variable set"
    assert items == sorted(items, key=lambda i: i["created_at"], reverse=True)
    assert "1" not in [i["detail"] for i in items]  # values are never exposed, only keys
    other = make_client()
    register(other, "eve@example.com")
    assert other.get(f"/api/services/{svc['id']}/activity").status_code == 404
