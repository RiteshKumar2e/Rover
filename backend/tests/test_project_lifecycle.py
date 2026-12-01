"""Project suspend / resume / delete, end to end: API -> recorded queue hand-off -> worker job against a
fake Docker that keeps real per-container state (so "stopped" means docker inspect says not running)."""
import json
from datetime import timedelta
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import AuditLog, Deployment, OrganizationMember, Project, ProjectOperation, Service, User
from app.services import project_lifecycle
from app.workers import pipeline, queue
from rover_engine.orchestration.runner import CommandResult
from tests.conftest import make_client, make_project, register, service_payload
from tests.test_pipeline import FakeDocker


class StatefulDocker(FakeDocker):
    """docker stop/start/inspect act on a per-container running flag."""

    def __init__(self):
        super().__init__()
        self.running: dict[str, bool] = {}
        self.stop_fails: set[str] = set()   # docker stop "succeeds" but the container keeps running
        self.start_fails: set[str] = set()  # docker start exits non-zero
        self.missing: set[str] = set()      # container removed behind Rover's back

    def run(self, args, *, on_line=None, capture=False, **kw):
        if args[0] == "docker" and len(args) > 1:
            sub, name = args[1], args[-1]
            if sub == "run":
                cname = args[args.index("--name") + 1] if "--name" in args else name
                self.running[cname] = True
            elif sub == "inspect":
                self.calls.append(list(args))
                if name in self.missing or name not in self.running:
                    return CommandResult(1, "")
                up = self.running[name]
                return CommandResult(0, json.dumps({"Status": "running" if up else "exited", "Running": up,
                                                    "ExitCode": 0}) + "|0")
            elif sub == "stop":
                self.calls.append(list(args))
                if name not in self.stop_fails:
                    self.running[name] = False
                return CommandResult(0)
            elif sub == "start":
                self.calls.append(list(args))
                if name in self.start_fails:
                    return CommandResult(1, "boom")
                self.running[name] = True
                return CommandResult(0)
        return super().run(args, on_line=on_line, capture=capture, **kw)


@pytest.fixture
def docker(monkeypatch):
    fake = StatefulDocker()
    monkeypatch.setattr(pipeline, "RUNNER", fake)
    monkeypatch.setattr(pipeline, "http_health", lambda host, port, path: (True, "HTTP 200"))
    monkeypatch.setattr(get_settings(), "health_check_timeout_seconds", 2)
    return fake


def _deployed(c, project_id: str, name: str, jobs) -> str:
    svc = c.post("/api/services", json=service_payload(project_id, name=name)).json()
    pipeline.build_and_deploy(svc["deployment"]["id"])
    return svc["id"]


def _run_worker(jobs) -> list[str]:
    """Run every recorded project job, like the region's worker would."""
    results = []
    pending = [kw for job, kw in jobs if job == project_lifecycle.WORKER_JOB]
    jobs[:] = [(j, kw) for j, kw in jobs if j != project_lifecycle.WORKER_JOB]
    for kw in pending:
        results.append(pipeline.project_service_operation(kw["item_id"], kw["job_id"]))
    return results


def _container(service_id: str) -> str:
    with SessionLocal() as db:
        svc = db.get(Service, service_id)
        return db.get(Deployment, svc.current_deployment_id).container_id


def _status(service_id: str) -> tuple[str, str | None]:
    with SessionLocal() as db:
        s = db.get(Service, service_id)
        return s.status, s.status_before_suspend


def _route(slug: str) -> Path:
    return Path(get_settings().traefik_routes_dir, f"{slug}.yml")


def test_suspend_and_resume_multiple_running_services(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a, b = _deployed(c, p["id"], "alpha", jobs), _deployed(c, p["id"], "beta", jobs)
    ca, cb = _container(a), _container(b)
    assert docker.running[ca] and docker.running[cb] and _route("alpha").exists()

    removed_before = list(docker.removed)  # the deploy itself clears the name with docker rm first
    r = c.post(f"/api/projects/{p['id']}/suspend")
    assert r.status_code == 202, r.text
    body = r.json()
    # Not reported as suspended until the worker has verified the containers.
    assert body["lifecycle_status"] == "suspending" and body["operation"]["status"] == "running"
    assert {i["action"] for i in body["operation"]["items"]} == {"stop"}

    assert _run_worker(jobs) == ["ok", "ok"]
    assert not docker.running[ca] and not docker.running[cb]  # really stopped
    assert [x for x in docker.removed[len(removed_before):] if x.startswith("rover-svc-")] == []  # never removed
    assert not _route("alpha").exists() and not _route("beta").exists()
    assert _status(a) == ("suspended", "live")
    state = c.get(f"/api/projects/{p['id']}/lifecycle").json()
    assert state["lifecycle_status"] == "suspended" and state["operation"]["status"] == "succeeded"
    assert c.get(f"/api/projects/{p['id']}").json()["suspended_at"] is not None

    # Configuration, env vars and history are untouched.
    envs = c.get(f"/api/services/{a}/env").json()
    assert {e["key"] for e in envs} == {"DATABASE_URL", "LOG_LEVEL"}
    assert len(c.get(f"/api/services/{a}/deploys").json()) == 1

    r = c.post(f"/api/projects/{p['id']}/resume")
    assert r.status_code == 202 and r.json()["lifecycle_status"] == "resuming"
    assert _run_worker(jobs) == ["ok", "ok"]
    assert docker.running[ca] and docker.running[cb] and _route("alpha").exists()
    assert [x for x in docker.removed[len(removed_before):] if x.startswith("rover-svc-")] == []
    assert _status(a) == ("live", None)
    state = c.get(f"/api/projects/{p['id']}/lifecycle").json()
    assert state["lifecycle_status"] == "active" and state["suspended_at"] is None
    with SessionLocal() as db:
        actions = [x.action for x in db.query(AuditLog).filter_by(target_id=p["id"]).all()]
    assert {"project.suspend_requested", "project.suspended", "project.resume_requested",
            "project.resumed"} <= set(actions)


def test_already_stopped_services_stay_stopped(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a, b = _deployed(c, p["id"], "alpha", jobs), _deployed(c, p["id"], "beta", jobs)
    draft = c.post("/api/services", json=service_payload(p["id"], name="draft", deploy_now=False)).json()["id"]
    with SessionLocal() as db:  # b was stopped by its owner before the suspension
        db.get(Service, b).status = "stopped"
        db.commit()
    docker.running[_container(b)] = False

    body = c.post(f"/api/projects/{p['id']}/suspend").json()
    actions = {i["service_name"]: i["action"] for i in body["operation"]["items"]}
    assert actions == {"alpha": "stop", "beta": "none", "draft": "none"}
    _run_worker(jobs)
    assert _status(b) == ("suspended", "stopped") and _status(draft) == ("suspended", "created")

    c.post(f"/api/projects/{p['id']}/resume")
    started = _run_worker(jobs)
    assert started == ["ok"]  # only alpha had a job
    assert docker.running[_container(a)] and not docker.running[_container(b)]
    assert _status(b) == ("stopped", None) and _status(draft) == ("created", None)
    assert c.get(f"/api/projects/{p['id']}/lifecycle").json()["lifecycle_status"] == "active"


def test_empty_project_suspends_immediately(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    body = c.post(f"/api/projects/{p['id']}/suspend").json()
    assert body["lifecycle_status"] == "suspended" and body["operation"]["status"] == "succeeded"
    assert c.post(f"/api/projects/{p['id']}/resume").json()["lifecycle_status"] == "active"


def test_partial_resume_failure_then_retry(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a, b = _deployed(c, p["id"], "alpha", jobs), _deployed(c, p["id"], "beta", jobs)
    c.post(f"/api/projects/{p['id']}/suspend")
    _run_worker(jobs)
    docker.start_fails.add(_container(b))

    c.post(f"/api/projects/{p['id']}/resume")
    assert sorted(_run_worker(jobs)) == ["failed", "ok"]
    state = c.get(f"/api/projects/{p['id']}/lifecycle").json()
    assert state["lifecycle_status"] == "resume_failed" and state["operation"]["status"] == "partial"
    failed = [i for i in state["operation"]["items"] if i["status"] == "failed"]
    assert failed[0]["service_name"] == "beta" and "docker start failed" in failed[0]["detail"]
    assert _status(a) == ("live", None) and _status(b) == ("suspended", "live")  # retryable
    # Deploys stay blocked until the project is whole again.
    assert c.post(f"/api/services/{a}/deploys", json={}).status_code == 409

    docker.start_fails.clear()
    r = c.post(f"/api/projects/{p['id']}/resume")
    assert [i["service_name"] for i in r.json()["operation"]["items"]] == ["beta"]  # only what is left
    assert _run_worker(jobs) == ["ok"]
    assert c.get(f"/api/projects/{p['id']}/lifecycle").json()["lifecycle_status"] == "active"
    assert _status(b) == ("live", None)


def test_unhealthy_resume_keeps_service_suspended(user, jobs, docker, monkeypatch):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a = _deployed(c, p["id"], "alpha", jobs)
    c.post(f"/api/projects/{p['id']}/suspend")
    _run_worker(jobs)
    monkeypatch.setattr(pipeline, "http_health", lambda host, port, path: (False, "ConnectionRefusedError"))
    c.post(f"/api/projects/{p['id']}/resume")
    assert _run_worker(jobs) == ["failed"]
    assert _status(a) == ("suspended", "live") and not docker.running[_container(a)]  # stopped again
    assert not _route("alpha").exists()


def test_stop_that_does_not_take_effect_is_reported(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a = _deployed(c, p["id"], "alpha", jobs)
    docker.stop_fails.add(_container(a))
    c.post(f"/api/projects/{p['id']}/suspend")
    assert _run_worker(jobs) == ["failed"]
    state = c.get(f"/api/projects/{p['id']}/lifecycle").json()
    assert state["lifecycle_status"] == "suspend_failed"
    assert "still running" in state["operation"]["items"][0]["detail"]
    assert _status(a) == ("live", None)  # never marked suspended while it runs

    docker.stop_fails.clear()  # retrying the suspension finishes it
    c.post(f"/api/projects/{p['id']}/suspend")
    assert _run_worker(jobs) == ["ok"]
    assert c.get(f"/api/projects/{p['id']}/lifecycle").json()["lifecycle_status"] == "suspended"


def test_missing_container_on_resume_releases_service(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a = _deployed(c, p["id"], "alpha", jobs)
    c.post(f"/api/projects/{p['id']}/suspend")
    _run_worker(jobs)
    docker.missing.add(_container(a))
    c.post(f"/api/projects/{p['id']}/resume")
    assert _run_worker(jobs) == ["failed"]
    assert _status(a) == ("failed", None)  # can be deployed again once the project is active
    r = c.post(f"/api/projects/{p['id']}/resume")  # nothing left to start: completes
    assert r.json()["lifecycle_status"] == "active"


def test_duplicate_and_conflicting_requests(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    _deployed(c, p["id"], "alpha", jobs)
    first = c.post(f"/api/projects/{p['id']}/suspend").json()
    again = c.post(f"/api/projects/{p['id']}/suspend").json()
    assert again["operation"]["id"] == first["operation"]["id"]  # idempotent, no second operation
    assert len([j for j, _ in jobs if j == project_lifecycle.WORKER_JOB]) == 1
    r = c.post(f"/api/projects/{p['id']}/resume")
    assert r.status_code == 409 and "being suspended" in r.json()["detail"]
    assert c.delete(f"/api/projects/{p['id']}", params={"confirm": p["name"]}).status_code == 409
    _run_worker(jobs)
    # Resuming an active project / suspending a suspended one are no-ops.
    assert c.post(f"/api/projects/{p['id']}/suspend").json()["operation"]["id"] == first["operation"]["id"]
    with SessionLocal() as db:
        assert db.query(ProjectOperation).filter_by(project_id=p["id"]).count() == 1


def test_concurrent_suspend_claims_once(user, jobs, docker):
    """Two requests that both saw 'active': the compare-and-set lets exactly one start an operation."""
    c = user["client"]
    p = make_project(c, user["org_id"])
    _deployed(c, p["id"], "alpha", jobs)
    with SessionLocal() as db1, SessionLocal() as db2:
        p1, p2 = db1.get(Project, p["id"]), db2.get(Project, p["id"])
        assert project_lifecycle._claim(db1, p1, ("active",), "suspending") is True
        db1.commit()
        assert project_lifecycle._claim(db2, p2, ("active",), "suspending") is False


def test_worker_unavailable(user, jobs, docker, local_worker_online, monkeypatch):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a = _deployed(c, p["id"], "alpha", jobs)
    # No worker heartbeat for the region: refused up front, nothing changes.
    local_worker_online.clear()
    r = c.post(f"/api/projects/{p['id']}/suspend")
    assert r.status_code == 503 and "No Rover worker" in r.json()["detail"]
    assert c.get(f"/api/projects/{p['id']}/lifecycle").json()["lifecycle_status"] == "active"
    local_worker_online.add("local")

    # Queue refuses the hand-off: the item fails honestly, the container keeps running.
    def refuse(job, **kw):
        raise queue.QueueUnavailable("job queue at 127.0.0.1:6379 did not accept the job (ConnectionError)")
    monkeypatch.setattr(queue, "ENQUEUE", refuse)
    r = c.post(f"/api/projects/{p['id']}/suspend")
    assert r.status_code == 202
    assert r.json()["lifecycle_status"] == "suspend_failed"
    assert "Could not hand off" in r.json()["operation"]["items"][0]["detail"]
    assert _status(a) == ("live", None) and docker.running[_container(a)]


def test_stale_operation_is_closed(user, jobs, docker):
    """The worker died mid-operation (or its database write failed): the operation expires as failed."""
    c = user["client"]
    p = make_project(c, user["org_id"])
    a = _deployed(c, p["id"], "alpha", jobs)
    c.post(f"/api/projects/{p['id']}/suspend")
    jobs.clear()  # the job is lost
    with SessionLocal() as db:
        op = db.query(ProjectOperation).filter_by(project_id=p["id"]).one()
        op.created_at = op.created_at - project_lifecycle.STALE_AFTER - timedelta(minutes=1)
        db.commit()
    state = c.get(f"/api/projects/{p['id']}/lifecycle").json()
    assert state["lifecycle_status"] == "suspend_failed" and state["operation"]["status"] == "failed"
    assert "No result from the worker" in state["operation"]["items"][0]["detail"]
    assert _status(a) == ("live", None)


def test_database_failure_during_request_changes_nothing(user, jobs, docker, monkeypatch):
    c = user["client"]
    p = make_project(c, user["org_id"])
    _deployed(c, p["id"], "alpha", jobs)

    def broken(*a, **kw):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(project_lifecycle, "audit", broken)
    with pytest.raises(RuntimeError):
        c.post(f"/api/projects/{p['id']}/suspend")
    monkeypatch.undo()
    with SessionLocal() as db:
        assert db.query(ProjectOperation).filter_by(project_id=p["id"]).count() == 0
    # The compare-and-set had already flipped the status in the failed transaction; it was rolled back.
    assert c.get(f"/api/projects/{p['id']}/lifecycle").json()["lifecycle_status"] == "active"
    assert [j for j, _ in jobs if j == project_lifecycle.WORKER_JOB] == []


def test_suspended_project_blocks_deploys_and_new_services(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    a = _deployed(c, p["id"], "alpha", jobs)
    c.post(f"/api/projects/{p['id']}/suspend")
    _run_worker(jobs)
    r = c.post(f"/api/services/{a}/deploys", json={})
    assert r.status_code == 409 and "suspended" in r.json()["detail"]
    assert c.post(f"/api/services/{a}/start").status_code == 409
    r = c.post("/api/services", json=service_payload(p["id"], name="new"))
    assert r.status_code == 409


def test_suspending_one_project_leaves_another_running(user, jobs, docker):
    c = user["client"]
    p1, p2 = make_project(c, user["org_id"], "One"), make_project(c, user["org_id"], "Two")
    a, other = _deployed(c, p1["id"], "alpha", jobs), _deployed(c, p2["id"], "omega", jobs)
    body = c.post(f"/api/projects/{p1['id']}/suspend").json()
    assert [i["service_name"] for i in body["operation"]["items"]] == ["alpha"]
    _run_worker(jobs)
    assert not docker.running[_container(a)]
    assert docker.running[_container(other)] and _status(other) == ("live", None) and _route("omega").exists()
    assert c.get(f"/api/projects/{p2['id']}/lifecycle").json()["lifecycle_status"] == "active"


def test_unauthorized_users(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"])
    outsider = make_client()
    register(outsider, email="eve@example.com")
    for path in ("suspend", "resume"):
        assert outsider.post(f"/api/projects/{p['id']}/{path}").status_code == 404
    assert outsider.get(f"/api/projects/{p['id']}/lifecycle").status_code == 404

    member = make_client()
    register(member, email="mo@example.com")
    with SessionLocal() as db:
        uid = db.query(User).filter_by(email="mo@example.com").one().id
        db.add(OrganizationMember(organization_id=user["org_id"], user_id=uid, role="member"))
        db.commit()
    assert member.get(f"/api/projects/{p['id']}/lifecycle").status_code == 200
    assert member.post(f"/api/projects/{p['id']}/suspend").status_code == 403
    assert member.delete(f"/api/projects/{p['id']}", params={"confirm": p["name"]}).status_code == 403
    assert make_client().post(f"/api/projects/{p['id']}/suspend").status_code == 401


def test_delete_suspended_empty_project(user, jobs, docker):
    c = user["client"]
    p = make_project(c, user["org_id"], "Gone")
    c.post(f"/api/projects/{p['id']}/suspend")
    assert c.delete(f"/api/projects/{p['id']}", params={"confirm": "Gone"}).status_code == 204
