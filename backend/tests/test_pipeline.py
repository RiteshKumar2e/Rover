"""Build worker / runtime lifecycle tests against a fake Docker + git runner."""
import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Deployment, LogLine, Service, ServiceMetric, UsageRecord
from app.workers import pipeline
from rover_engine.orchestration.runner import CommandResult
from tests.conftest import make_project, service_payload


class FakeDocker:
    def __init__(self, build_ok=True, container_running=True):
        self.calls: list[list[str]] = []
        self.build_ok = build_ok
        self.container_running = container_running
        self.removed: list[str] = []
        self.crash_on_run = False
        self.built: dict[str, str] = {}  # image ref -> rover.build-key label
        self.traefik_metrics = ""  # Prometheus text served by the fake Traefik

    def run(self, args, *, on_line=None, capture=False, **kw):
        self.calls.append(list(args))
        emit = on_line or (lambda _l: None)
        if args[0] == "git":
            if "clone" in args:
                dest = args[-1]
                os.makedirs(dest, exist_ok=True)
                Path(dest, "package.json").write_text(json.dumps(
                    {"dependencies": {"express": "4"}, "scripts": {"start": "node server.js"}}))
                emit("Cloning into 'src'...")
                return CommandResult(0)
            if "rev-parse" in args:
                return CommandResult(0, "c0ffee" * 6 + "abcd")
            if "log" in args:
                return CommandResult(0, "Initial commit")
            return CommandResult(0)
        sub = args[1]
        if sub == "build":
            ref = args[args.index("-t") + 1]
            key = next((a.split("=", 1)[1] for a in args if a.startswith("rover.build-key=")), "")
            if self.build_ok:
                self.built[ref] = key
            emit("#5 [3/5] RUN npm ci")
            emit("npm ERR! boom" if not self.build_ok else "#5 DONE 3.2s")
            return CommandResult(0 if self.build_ok else 1)
        if sub == "rm":
            self.removed.append(args[-1])
            return CommandResult(0)
        if sub == "images":
            want = next((a.split("=", 2)[2] for a in args if a.startswith("label=rover.build-key=")), None)
            refs = [r for r, k in reversed(self.built.items())
                    if r.startswith(args[-1] + ":") and (want is None or k == want)]
            return CommandResult(0, "\n".join(refs))
        if sub == "tag":
            self.built[args[3]] = self.built.get(args[2], "")
            return CommandResult(0)
        if sub == "rmi":
            self.built.pop(args[-1], None)
            return CommandResult(0)
        if sub == "stop":
            self.container_running = False
            return CommandResult(0)
        if sub in ("start", "restart"):
            self.container_running = True
            return CommandResult(0)
        if sub == "run":
            # A freshly started container runs (stopping the old one must not leak into it) unless it crashes.
            self.container_running = not self.crash_on_run
            return CommandResult(0, "deadbeef")
        if sub == "inspect":
            running = self.container_running
            state = {"Status": "running" if running else "exited", "Running": running, "ExitCode": 0 if running else 1}
            return CommandResult(0, json.dumps(state) + "|2")
        if sub == "stats":
            return CommandResult(0, json.dumps({"CPUPerc": "3.0%", "MemUsage": "64MiB / 512MiB", "NetIO": "1kB / 2kB"}))
        if sub == "exec" and "http://127.0.0.1:8082/metrics" in args:
            return CommandResult(0, self.traefik_metrics)
        if sub == "logs":
            emit("2026-01-01T00:00:00.000000000Z Server listening on 10000")
            return CommandResult(0)
        return CommandResult(0)

    def run_args(self) -> list[str]:
        return next(c for c in self.calls if c[:2] == ["docker", "run"])


@pytest.fixture
def docker(monkeypatch):
    fake = FakeDocker()
    monkeypatch.setattr(pipeline, "RUNNER", fake)
    monkeypatch.setattr(pipeline, "http_health", lambda host, port, path: (True, "HTTP 200"))
    monkeypatch.setattr(get_settings(), "health_check_timeout_seconds", 3)
    monkeypatch.setattr(get_settings(), "route_switch_grace_seconds", 0)
    return fake


def _queued(user, jobs, **kw) -> tuple[str, str]:
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"], **kw)).json()
    return svc["id"], svc["deployment"]["id"]


def _deploy_again(user, svc_id) -> str:
    return user["client"].post(f"/api/services/{svc_id}/deploys", json={}).json()["id"]


def test_successful_deploy_goes_live(user, jobs, docker):
    svc_id, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "live"
    with SessionLocal() as db:
        dep, svc = db.get(Deployment, dep_id), db.get(Service, svc_id)
        assert dep.status == "live" and dep.build_status == "succeeded"
        assert dep.commit_sha.startswith("c0ffee") and dep.commit_message == "Initial commit"
        assert dep.image_ref == f"rover/api-server:{dep_id[:12]}"
        assert dep.config_snapshot["runtime"] == "node"  # auto-detected
        assert svc.status == "live" and svc.current_deployment_id == dep_id
        streams = {ln.stream for ln in db.query(LogLine).filter_by(deployment_id=dep_id)}
        assert {"build", "deploy"} <= streams
    route = Path(get_settings().traefik_routes_dir, "api-server.yml").read_text()
    assert "Host(`api-server.onrover.test`)" in route and f"rover-svc-api-server-{dep_id[:8]}:10000" in route
    args = docker.run_args()
    assert "--cap-drop=ALL" in args and "--read-only" in args and "--memory=750m" in args  # free plan
    assert "postgres://secret-value" not in " ".join(args)
    build = next(c for c in docker.calls if c[:2] == ["docker", "build"])
    assert any(a.startswith("id=rover_env,src=") for a in build)  # env via BuildKit secret


def test_redeploy_of_an_unchanged_commit_reuses_the_image_without_building(user, jobs, docker):
    svc_id, first = _queued(user, jobs)
    assert pipeline.build_and_deploy(first) == "live"
    builds = sum(1 for c in docker.calls if c[:2] == ["docker", "build"])
    second = _deploy_again(user, svc_id)
    assert pipeline.build_and_deploy(second) == "live"
    assert sum(1 for c in docker.calls if c[:2] == ["docker", "build"]) == builds  # no second build
    with SessionLocal() as db:
        assert db.get(Deployment, second).image_ref == f"rover/api-server:{second[:12]}"
        logs = " ".join(ln.message for ln in db.query(LogLine).filter_by(deployment_id=second))
    assert "Nothing to rebuild" in logs
    assert ["docker", "tag", f"rover/api-server:{first[:12]}", f"rover/api-server:{second[:12]}"] in docker.calls


def test_changed_build_variable_forces_a_rebuild():
    base = pipeline.build_key("k", "sha", b"FROM node", b"A=1\n", ".")
    assert base == pipeline.build_key("k", "sha", b"FROM node", b"A=1\n", ".")
    assert base != pipeline.build_key("k", "sha", b"FROM node", b"A=2\n", ".")
    assert base != pipeline.build_key("k", "sha2", b"FROM node", b"A=1\n", ".")
    assert base != pipeline.build_key("k", "sha", b"FROM node:22", b"A=1\n", ".")
    assert base != pipeline.build_key("k", "sha", b"FROM node", b"A=1\n", "apps/web")


def test_second_deploy_supersedes_and_retires_old_container(user, jobs, docker):
    svc_id, first = _queued(user, jobs)
    pipeline.build_and_deploy(first)
    second = _deploy_again(user, svc_id)
    assert pipeline.build_and_deploy(second) == "live"
    with SessionLocal() as db:
        assert db.get(Deployment, first).status == "superseded"
        assert db.get(Service, svc_id).current_deployment_id == second
    assert f"rover-svc-api-server-{first[:8]}" in docker.removed
    old = f"rover-svc-api-server-{first[:8]}"
    stop_at = next(i for i, c in enumerate(docker.calls) if c[:2] == ["docker", "stop"] and c[-1] == old)
    rm_at = max(i for i, c in enumerate(docker.calls) if c[:2] == ["docker", "rm"] and c[-1] == old)
    assert stop_at < rm_at  # graceful SIGTERM first (audit F11), removal after


def test_build_failure_keeps_previous_version_live(user, jobs, docker):
    svc_id, first = _queued(user, jobs)
    pipeline.build_and_deploy(first)
    docker.build_ok = False
    docker.built.clear()  # a new commit: nothing to reuse
    second = _deploy_again(user, svc_id)
    assert pipeline.build_and_deploy(second) == "failed"
    with SessionLocal() as db:
        dep = db.get(Deployment, second)
        assert dep.status == "failed" and dep.build_status == "failed"
        assert "Image build failed" in dep.error_message
        svc = db.get(Service, svc_id)
        assert svc.status == "live" and svc.current_deployment_id == first
        assert db.get(Deployment, first).status == "live"


def test_health_check_failure_fails_deploy(user, jobs, docker, monkeypatch):
    monkeypatch.setattr(pipeline, "http_health", lambda *a: (False, "ConnectionRefusedError"))
    svc_id, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "failed"
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        assert dep.status == "failed" and "Health check failed" in dep.error_message
        assert db.get(Service, svc_id).status == "failed"
    assert f"rover-svc-api-server-{dep_id[:8]}" in docker.removed


def test_crashing_container_fails_deploy(user, jobs, docker):
    docker.crash_on_run = True
    _, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "failed"
    with SessionLocal() as db:
        assert "Container exited" in db.get(Deployment, dep_id).error_message


def test_cancel_requested_before_build(user, jobs, docker):
    _, dep_id = _queued(user, jobs)
    with SessionLocal() as db:
        db.get(Deployment, dep_id).cancel_requested = True
        db.commit()
    assert pipeline.build_and_deploy(dep_id) == "cancelled"
    with SessionLocal() as db:
        assert db.get(Deployment, dep_id).status == "cancelled"


def test_rollback_skips_build(user, jobs, docker):
    svc_id, first = _queued(user, jobs)
    pipeline.build_and_deploy(first)
    second = _deploy_again(user, svc_id)
    pipeline.build_and_deploy(second)
    docker.calls.clear()
    rb = user["client"].post(f"/api/deploys/{first}/rollback").json()
    assert pipeline.build_and_deploy(rb["id"]) == "live"
    assert not any(c[:2] == ["docker", "build"] for c in docker.calls)
    assert any(c[:2] == ["docker", "run"] and c[-1] == f"rover/api-server:{first[:12]}" for c in docker.calls)


def test_runtime_sweep_records_metrics_logs_and_usage(user, jobs, docker):
    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)
    pipeline.runtime_sweep()
    with SessionLocal() as db:  # pretend the previous sample was 30s ago
        first = db.query(ServiceMetric).filter_by(service_id=svc_id).one()
        first.ts = first.ts - timedelta(seconds=30)
        db.commit()
    pipeline.runtime_sweep()
    with SessionLocal() as db:
        usage = db.query(UsageRecord).filter_by(organization_id=user["org_id"], metric="instance_seconds").one()
        assert 29 <= usage.quantity <= 31  # real elapsed running time, not a guess
        m = db.query(ServiceMetric).filter_by(service_id=svc_id).order_by(ServiceMetric.ts.desc()).first()
        assert m.cpu_percent == 3.0 and m.restart_count == 2 and m.healthy is True
        assert db.query(LogLine).filter_by(service_id=svc_id, stream="runtime").count() >= 1
        assert db.query(UsageRecord).filter_by(organization_id=user["org_id"], metric="instance_seconds").count() == 1


def _traefik_bytes(req: int, resp: int, slug: str = "api-server") -> str:
    return "\n".join([
        "# TYPE traefik_service_requests_bytes_total counter",
        f'traefik_service_requests_bytes_total{{code="200",method="GET",protocol="http",service="svc-{slug}@file"}} {req}',
        f'traefik_service_responses_bytes_total{{code="200",method="GET",protocol="http",service="svc-{slug}@file"}} {resp}',
        f'traefik_service_responses_bytes_total{{code="404",method="GET",protocol="http",service="svc-{slug}@file"}} 1e+03',
        'traefik_service_responses_bytes_total{code="200",method="GET",protocol="http",service="noop@internal"} 99999',
        'traefik_entrypoint_responses_bytes_total{code="200",entrypoint="web",method="GET",protocol="http"} 77777',
    ])


def test_bandwidth_is_metered_from_traefik(user, jobs, docker, monkeypatch):
    monkeypatch.setattr(pipeline, "_BANDWIDTH_SEEN", {})
    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)

    def used() -> list[int]:
        with SessionLocal() as db:
            return [u.quantity for u in db.query(UsageRecord).filter_by(
                organization_id=user["org_id"], metric="bandwidth_bytes")]

    docker.traefik_metrics = _traefik_bytes(100, 4000)
    pipeline.runtime_sweep()
    assert used() == []  # the first reading after a worker start is only the baseline
    docker.traefik_metrics = _traefik_bytes(300, 9000)
    pipeline.runtime_sweep()
    assert used() == [200 + 5000]  # only this service's routes, requests and responses
    docker.traefik_metrics = _traefik_bytes(50, 500)  # Traefik restarted: counters began again
    pipeline.runtime_sweep()
    assert sorted(used()) == [50 + 500 + 1000, 5200]
    exec_call = next(c for c in docker.calls if c[:2] == ["docker", "exec"])
    assert exec_call[2] == "rover-traefik" and exec_call[-1] == "http://127.0.0.1:8082/metrics"

    ov = user["client"].get(f"/api/orgs/{user['org_id']}/overview").json()
    bandwidth = next(u for u in ov["usage"] if u["key"] == "bandwidth_gb")
    assert bandwidth["used"] == round((5200 + 1550) / 1000**3, 2) and bandwidth["state"] == "ok"


def test_bandwidth_over_the_limit_blocks_new_deploys(user, jobs):
    from app.services.quotas import QuotaExceeded, check_can_run, record_usage
    with SessionLocal() as db:
        record_usage(db, user["org_id"], "bandwidth_bytes", 11 * 1000**3)  # free plan: 10 GB
        db.commit()
        with pytest.raises(QuotaExceeded, match="Bandwidth for this billing period is used up"):
            check_can_run(db, user["org_id"])


def test_stop_and_start_lifecycle(user, jobs, docker):
    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)
    route = Path(get_settings().traefik_routes_dir, "api-server.yml")
    pipeline.lifecycle("stop_service", svc_id)
    with SessionLocal() as db:
        assert db.get(Service, svc_id).status == "stopped"
    assert not route.exists()
    pipeline.lifecycle("start_service", svc_id)
    with SessionLocal() as db:
        assert db.get(Service, svc_id).status == "live"
    assert route.exists()


def test_stop_not_confirmed_by_docker_is_not_recorded_as_stopped(user, jobs, docker, monkeypatch):
    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)
    real_run = docker.run

    def stubborn(args, **kw):  # the daemon accepts "docker stop" but the container keeps running
        if args[:2] == ["docker", "stop"]:
            return CommandResult(0)
        return real_run(args, **kw)
    monkeypatch.setattr(docker, "run", stubborn)
    assert pipeline.lifecycle("stop_service", svc_id) == "failed"
    with SessionLocal() as db:
        assert db.get(Service, svc_id).status == "live"
    assert Path(get_settings().traefik_routes_dir, "api-server.yml").exists()  # still routed: still serving


def test_start_that_crashes_reports_failure(user, jobs, docker):
    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)
    pipeline.lifecycle("stop_service", svc_id)
    docker_start = docker.run

    def crashing(args, **kw):
        res = docker_start(args, **kw)
        if args[:2] == ["docker", "start"]:
            docker.container_running = False  # the app exits right after "docker start" returns 0
        return res
    docker.run = crashing
    assert pipeline.lifecycle("start_service", svc_id) == "failed"
    with SessionLocal() as db:
        assert db.get(Service, svc_id).status == "failed"
    assert not Path(get_settings().traefik_routes_dir, "api-server.yml").exists()


def test_stale_deployment_is_failed_and_service_released(user, jobs, docker):
    from datetime import timedelta

    from app.models.base import utcnow
    from sqlalchemy import update

    svc_id, stale = _queued(user, jobs)
    with SessionLocal() as db:
        db.get(Deployment, stale).status = "building"
        db.commit()
        db.execute(update(Deployment).where(Deployment.id == stale).values(updated_at=utcnow() - timedelta(hours=3)))
        db.commit()
    fresh = _deploy_again(user, svc_id)
    with SessionLocal() as db:
        db.get(Deployment, fresh).status = "building"  # a build that is genuinely running right now
        db.commit()
    assert pipeline.fail_stale_deployments() == 1
    with SessionLocal() as db:
        assert db.get(Deployment, stale).status == "failed" and "worker stopped" in db.get(Deployment, stale).error_message
        assert db.get(Deployment, fresh).status == "building"


def test_orphaned_job_records_are_closed(user, jobs, docker, monkeypatch):
    from datetime import timedelta

    from app.models import Service, WorkerJob
    from app.models.base import utcnow

    svc_id, ended = _queued(user, jobs)
    in_progress = _deploy_again(user, svc_id)
    old = utcnow() - timedelta(hours=3)
    with SessionLocal() as db:
        db.get(Deployment, ended).status = "failed"
        db.get(Deployment, in_progress).status = "building"
        db.query(WorkerJob).delete()
        ended_job = WorkerJob(kind="build_and_deploy", status="running", service_id=svc_id, deployment_id=ended,
                              enqueued_at=old)
        slow_job = WorkerJob(kind="build_and_deploy", status="running", service_id=svc_id, deployment_id=in_progress,
                             enqueued_at=old)
        recent_job = WorkerJob(kind="build_and_deploy", status="enqueued", service_id=svc_id, deployment_id=ended)
        db.add_all([ended_job, slow_job, recent_job])
        db.commit()
        ids = ended_job.id, slow_job.id, recent_job.id

    monkeypatch.setattr(get_settings(), "platform_admins", user["me"]["user"]["email"])
    c = user["client"]
    # The Infrastructure page counts only work that can still happen, right away.
    assert c.get("/api/infrastructure").json()["jobs"] == {"queued": 0, "running": 1}

    assert pipeline.close_orphaned_jobs() == 1
    with SessionLocal() as db:
        assert db.get(WorkerJob, ids[0]).status == "failed" and db.get(WorkerJob, ids[0]).finished_at
        assert db.get(WorkerJob, ids[1]).status == "running"  # its deployment is still building
        assert db.get(WorkerJob, ids[2]).status == "enqueued"  # too recent to judge
        db.get(Service, svc_id).deleted_at = utcnow()
        db.add(WorkerJob(kind="delete_service", status="enqueued", service_id=svc_id, enqueued_at=old))
        db.commit()
    assert c.get("/api/infrastructure").json()["jobs"] == {"queued": 0, "running": 0}  # deleted service: gone
    assert pipeline.close_orphaned_jobs() == 2
    with SessionLocal() as db:
        assert db.query(WorkerJob).filter_by(kind="delete_service").one().status == "cancelled"


def test_wrong_root_directory_explains_itself(user, jobs, docker):
    svc_id, dep_id = _queued(user, jobs, root_directory="src")
    real = docker.run

    def clone_with_src(args, **kw):  # repository root has package.json; "src" exists but is not the project
        res = real(args, **kw)
        if args[0] == "git" and "clone" in args:
            os.makedirs(os.path.join(args[-1], "src"), exist_ok=True)
        return res
    docker.run = clone_with_src
    assert pipeline.build_and_deploy(dep_id) == "failed"
    with SessionLocal() as db:
        assert "Clear Root directory" in db.get(Deployment, dep_id).error_message


# ---- disk hygiene (audit F3) ---------------------------------------------------------------------------
class ImageDocker(FakeDocker):
    """FakeDocker that also tracks built images, like `docker images` (newest first) and `docker rmi`."""

    def __init__(self):
        super().__init__()
        self.images: list[str] = []

    def run(self, args, **kw):
        if args[:2] == ["docker", "build"]:
            self.images.insert(0, args[args.index("-t") + 1])
        if args[:2] == ["docker", "images"]:
            self.calls.append(list(args))
            if any(a.startswith("label=rover.build-key=") for a in args):
                return CommandResult(0, "")  # these tests deploy one commit repeatedly: build every time
            return CommandResult(0, "\n".join(i for i in self.images if i.startswith(args[-1] + ":")))
        if args[:2] == ["docker", "rmi"]:
            self.calls.append(list(args))
            self.images.remove(args[-1])
            return CommandResult(0)
        if args[:3] == ["docker", "image", "inspect"]:
            self.calls.append(list(args))
            return CommandResult(0 if args[-1] in self.images else 1, "")
        return super().run(args, **kw)


@pytest.fixture
def image_docker(docker, monkeypatch):
    fake = ImageDocker()
    monkeypatch.setattr(pipeline, "RUNNER", fake)
    monkeypatch.setattr(get_settings(), "image_retention", 2)
    return fake


def test_old_images_are_removed_after_a_deploy_keeping_the_newest(user, jobs, image_docker):
    svc_id, first = _queued(user, jobs)
    deps = [first]
    assert pipeline.build_and_deploy(first) == "live"
    for _ in range(3):
        deps.append(_deploy_again(user, svc_id))
        assert pipeline.build_and_deploy(deps[-1]) == "live"
    assert image_docker.images == [f"rover/api-server:{d[:12]}" for d in reversed(deps[-2:])]


def test_rollback_to_a_removed_image_fails_with_a_clear_reason(user, jobs, image_docker):
    svc_id, first = _queued(user, jobs)
    pipeline.build_and_deploy(first)
    for _ in range(2):
        pipeline.build_and_deploy(_deploy_again(user, svc_id))
    rb = user["client"].post(f"/api/deploys/{first}/rollback").json()
    assert pipeline.build_and_deploy(rb["id"]) == "failed"
    with SessionLocal() as db:
        assert "no longer on this worker" in db.get(Deployment, rb["id"]).error_message
        assert db.get(Service, svc_id).status == "live"  # the current version keeps serving


def test_deleting_a_service_removes_its_images_and_network(user, jobs, image_docker):
    svc_id, first = _queued(user, jobs)
    pipeline.build_and_deploy(first)
    user["client"].delete(f"/api/services/{svc_id}")
    pipeline.lifecycle("delete_service", svc_id)
    assert image_docker.images == []
    assert any(c[:3] == ["docker", "network", "rm"] for c in image_docker.calls)


def test_runtime_logs_mask_secret_env_values(user, jobs, docker, monkeypatch):
    """Audit F13: an app that prints a secret env var must not have it stored in runtime logs."""
    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)
    real = docker.run

    def logs_with_secret(args, **kw):
        if args[:2] == ["docker", "logs"]:
            (kw.get("on_line") or (lambda _l: None))("2026-01-01T00:00:01.000000000Z connecting to postgres://secret-value")
            return CommandResult(0)
        return real(args, **kw)
    monkeypatch.setattr(docker, "run", logs_with_secret)
    pipeline.runtime_sweep()
    with SessionLocal() as db:
        lines = [ln.message for ln in db.query(LogLine).filter_by(service_id=svc_id, stream="runtime")]
    assert any("connecting to" in m for m in lines)
    assert not any("postgres://secret-value" in m for m in lines)


def test_retention_is_off_by_default_and_prunes_only_old_rows(user, jobs, docker, monkeypatch):
    """Audit F15: logs/metrics grew forever; cleanup exists but deletes nothing unless the operator opts in."""
    from datetime import timedelta

    from app.models import ServiceMetric
    from app.models.base import utcnow

    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)
    with SessionLocal() as db:
        old = utcnow() - timedelta(days=30)
        db.add(LogLine(service_id=svc_id, deployment_id=dep_id, stream="runtime", message="old", ts=old))
        db.add(ServiceMetric(service_id=svc_id, ts=old))
        db.add(ServiceMetric(service_id=svc_id, ts=utcnow()))
        db.commit()
    assert pipeline.prune_old_rows() == {"log_lines": 0, "service_metrics": 0, "user_sessions": 0, "email_tokens": 0}
    monkeypatch.setattr(get_settings(), "log_retention_days", 14)
    monkeypatch.setattr(get_settings(), "metrics_retention_days", 7)
    assert pipeline.prune_old_rows() == {"log_lines": 1, "service_metrics": 1, "user_sessions": 0, "email_tokens": 0}
    with SessionLocal() as db:
        assert db.query(LogLine).filter_by(service_id=svc_id, message="old").count() == 0
        assert db.query(LogLine).filter_by(service_id=svc_id).count() > 0  # recent build/deploy logs kept
        assert db.query(ServiceMetric).filter_by(service_id=svc_id).count() == 1


def test_node_build_command_without_install_installs_dependencies_first(user, jobs, docker, monkeypatch):
    """Regression (2026-12-07): build command `npm run build` -> `next: not found`; deps were never installed."""
    written = {}
    real_render = pipeline.render_dockerfile
    monkeypatch.setattr(pipeline, "render_dockerfile", lambda spec: written.setdefault("df", real_render(spec)))
    svc_id, dep_id = _queued(user, jobs, runtime="node", build_command="npm run build", start_command="npm start")
    assert pipeline.build_and_deploy(dep_id) == "live"
    df = written["df"].splitlines()
    install = next(i for i, ln in enumerate(df) if "npm install" in ln)
    assert install < next(i for i, ln in enumerate(df) if "npm run build" in ln)
    with SessionLocal() as db:
        msgs = [ln.message for ln in db.query(LogLine).filter_by(deployment_id=dep_id)]
    assert any("does not install dependencies" in m for m in msgs)
    assert any("package manager npm" in m and "install: npm install" in m for m in msgs)


def test_monorepo_member_is_built_from_the_workspace_root(user, jobs, docker, monkeypatch):
    """apps/web of a pnpm workspace: install at the root (lockfile, packages/*), build and run in apps/web."""
    written = {}
    real_render = pipeline.render_dockerfile
    monkeypatch.setattr(pipeline, "render_dockerfile", lambda spec: written.setdefault("df", real_render(spec)))
    svc_id, dep_id = _queued(user, jobs, runtime="node", root_directory="apps/web", build_command="pnpm run build",
                             start_command="pnpm start")
    real = docker.run

    def clone_workspace(args, **kw):
        res = real(args, **kw)
        if args[0] == "git" and "clone" in args:
            root = args[-1]
            os.makedirs(os.path.join(root, "apps", "web"), exist_ok=True)
            Path(root, "pnpm-workspace.yaml").write_text("packages: ['apps/*']\n")
            Path(root, "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
            Path(root, "package.json").write_text(json.dumps({"private": True, "packageManager": "pnpm@9.15.0"}))
            Path(root, "apps", "web", "package.json").write_text(json.dumps(
                {"scripts": {"build": "next build", "start": "next start"}, "dependencies": {"next": "15"}}))
        return res
    docker.run = clone_workspace
    assert pipeline.build_and_deploy(dep_id) == "live"
    df = written["df"].splitlines()
    assert any("pnpm install --frozen-lockfile" in ln for ln in df)  # pnpm version: corepack, from the root's pin
    assert df.index("WORKDIR /app/apps/web") < next(i for i, ln in enumerate(df) if "pnpm run build" in ln)
    build = next(c for c in docker.calls if c[:2] == ["docker", "build"])
    assert not build[-1].replace("\\", "/").endswith("apps/web")  # context = workspace root
    assert any(a.startswith("--tmpfs=/app/apps/web/.next/cache") for a in docker.run_args())
    with SessionLocal() as db:
        assert db.get(Deployment, dep_id).config_snapshot["app_dir"] == "apps/web"


def test_build_script_tool_that_is_not_declared_fails_before_building(user, jobs, docker):
    svc_id, dep_id = _queued(user, jobs, runtime="node", build_command="npm run build")
    real = docker.run

    def clone_without_next(args, **kw):
        res = real(args, **kw)
        if args[0] == "git" and "clone" in args:
            Path(args[-1], "package.json").write_text(json.dumps(
                {"scripts": {"build": "next build", "start": "next start"}, "dependencies": {"react": "19"}}))
        return res
    docker.run = clone_without_next
    assert pipeline.build_and_deploy(dep_id) == "failed"
    assert not any(c[:2] == ["docker", "build"] for c in docker.calls)  # no doomed image build
    with SessionLocal() as db:
        assert "does not declare `next`" in db.get(Deployment, dep_id).error_message


def test_recreated_gateway_is_reattached_to_live_service_networks(user, jobs, docker, monkeypatch):
    """Regression (2026-12-07): `compose up` recreated Traefik, which lost rover-net-<slug>; the route
    file was still there, so the service answered 502 until it was redeployed."""
    monkeypatch.setattr(get_settings(), "traefik_container", "rover-traefik")
    svc_id, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "live"
    docker.calls.clear()
    assert pipeline.reattach_gateway() == 1
    assert ["docker", "network", "connect", "rover-net-api-server", "rover-traefik"] in docker.calls
    docker.calls.clear()
    pipeline.sync_all_routes()  # worker start-up
    assert ["docker", "network", "connect", "rover-net-api-server", "rover-traefik"] in docker.calls


def _django_clone(docker, settings: str):
    real = docker.run

    def clone_django(args, **kw):
        res = real(args, **kw)
        if args[0] == "git" and "clone" in args:
            root = args[-1]
            os.remove(os.path.join(root, "package.json"))
            os.makedirs(os.path.join(root, "proj"), exist_ok=True)
            Path(root, "requirements.txt").write_text("django\ngunicorn\n")
            Path(root, "manage.py").write_text("os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'proj.settings')\n")
            Path(root, "proj", "settings.py").write_text(settings)
            os.makedirs(os.path.join(root, "frontend"), exist_ok=True)
            Path(root, "frontend", "package.json").write_text(json.dumps({"scripts": {"build": "vite build"}}))
        return res
    docker.run = clone_django


def test_django_release_rejecting_its_own_hostname_never_replaces_the_live_one(user, jobs, docker, monkeypatch):
    _django_clone(docker, "ALLOWED_HOSTS = ['old.up.railway.app']\nSTATIC_ROOT = 'staticfiles'\n")
    monkeypatch.setattr(pipeline, "http_health", lambda host, port, path, host_header=None:
                        (True, "HTTP 400" if host_header else "HTTP 200"))
    svc_id, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "failed"
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        assert "not in ALLOWED_HOSTS" in dep.error_message and "api-server.onrover.test" in dep.error_message
        logs = " ".join(ln.message for ln in db.query(LogLine).filter_by(deployment_id=dep_id))
    assert "Front-end found in frontend/package.json" in logs and "collectstatic --noinput" in logs
    assert "ALLOWED_HOSTS without api-server.onrover.test" in logs
    with SessionLocal() as db:
        assert db.get(Service, svc_id).current_deployment_id is None  # traffic never switched to it


def test_django_app_that_allows_its_hostname_goes_live_with_the_hostname_in_its_env(user, jobs, docker, monkeypatch):
    _django_clone(docker, "import os\nALLOWED_HOSTS = [os.getenv('ROVER_EXTERNAL_HOSTNAME', 'localhost')]\n")
    seen = []
    monkeypatch.setattr(pipeline, "http_health", lambda host, port, path, host_header=None:
                        (seen.append(host_header), (True, "HTTP 200"))[1])
    _svc_id, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "live"
    assert "api-server.onrover.test" in seen


def test_plan_cpu_above_the_host_is_capped_instead_of_failing_the_deploy(user, jobs, docker, monkeypatch):
    monkeypatch.setattr(pipeline, "host_cpu_millicores", lambda: 2000)
    monkeypatch.setattr(pipeline, "instance_limits", lambda db, org: (512, 8000))
    _svc_id, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "live"
    assert "--cpus=2.000" in docker.run_args()
    with SessionLocal() as db:
        logs = " ".join(ln.message for ln in db.query(LogLine).filter_by(deployment_id=dep_id))
    assert "this worker has 2; using 2" in logs


def test_crash_reason_names_the_app_error():
    lines = [
        "2026-12-08T13:29:56.628501658Z   File \"/app/isekai_tracker/settings.py\", line 32, in <module>",
        "2026-12-08T13:29:56.628510833Z django.core.exceptions.ImproperlyConfigured: SECRET_KEY environment variable must be set.",
        "2026-12-08T13:29:56.628514950Z SECRET_KEY environment variable must be set.",
        "2026-12-08T13:29:56.752903830Z [2026-12-08 13:29:56 +0000] [8] [ERROR] Reason: Worker failed to boot.",
    ]
    assert pipeline.crash_reason(lines) == "ImproperlyConfigured: SECRET_KEY environment variable must be set."
    assert pipeline.crash_reason(["Error: Cannot find module '/app/server.js'"]) == "Error: Cannot find module '/app/server.js'"
    assert pipeline.crash_reason(["listening on 3000", "[ERROR] boom"]) == ""


def test_only_variables_that_change_the_build_decide_image_reuse():
    env = {"SECRET_KEY": "s", "DATABASE_URL": "postgres://x", "VITE_API_URL": "https://a", "NODE_ENV": "production",
           "SENTRY_RELEASE": "1"}
    assert pipeline.build_env_for_key(env, "python", "django", "RUN pip install -r requirements.txt") == {
        "VITE_API_URL": "https://a", "NODE_ENV": "production"}
    named = pipeline.build_env_for_key(env, "node", None, "RUN npm run build && echo $SENTRY_RELEASE")
    assert "SENTRY_RELEASE" in named and "SECRET_KEY" not in named
    assert pipeline.build_env_for_key(env, "docker", None, "") == env
    assert pipeline.build_env_for_key(env, "node", "next", "") == env


def _set_env(user, svc_id, key, value):
    r = user["client"].put(f"/api/services/{svc_id}/env", json={"key": key, "value": value, "is_secret": True})
    assert r.status_code == 200, r.text


def test_a_new_runtime_variable_redeploys_the_built_image_but_a_bundled_one_rebuilds(user, jobs, docker):
    svc_id, first = _queued(user, jobs)
    assert pipeline.build_and_deploy(first) == "live"
    builds = lambda: sum(1 for c in docker.calls if c[:2] == ["docker", "build"])  # noqa: E731
    before = builds()
    _set_env(user, svc_id, "API_TOKEN", "runtime-only-value")
    assert pipeline.build_and_deploy(_deploy_again(user, svc_id)) == "live"
    assert builds() == before  # reused: the image does not depend on API_TOKEN
    _set_env(user, svc_id, "VITE_API_URL", "https://api.example.test")
    assert pipeline.build_and_deploy(_deploy_again(user, svc_id)) == "live"
    assert builds() == before + 1


def test_missing_signing_key_is_generated_saved_and_masked(user, jobs):
    from app.models import EnvironmentVariable
    from app.security.crypto import decrypt
    from app.workers.logsink import LogSink

    svc_id, dep_id = _queued(user, jobs)
    env: dict[str, str] = {}
    sink = LogSink(svc_id, dep_id, "deploy", [])
    made = pipeline.provide_secret_keys(svc_id, ["SECRET_KEY", "STRIPE_SECRET_KEY", "DJANGO_SECRET_KEY"], env, [sink])
    assert made == ["SECRET_KEY", "DJANGO_SECRET_KEY"]  # an outside service's key is never invented
    assert len(env["SECRET_KEY"]) >= 50 and env["SECRET_KEY"] != env["DJANGO_SECRET_KEY"]
    assert env["SECRET_KEY"] in sink.secrets
    with SessionLocal() as db:
        ev = db.query(EnvironmentVariable).filter_by(service_id=svc_id, key="SECRET_KEY").one()
        assert ev.is_secret and decrypt(ev.value_encrypted) == env["SECRET_KEY"]
    again = {"SECRET_KEY": env["SECRET_KEY"]}
    assert pipeline.provide_secret_keys(svc_id, ["SECRET_KEY"], again, []) == []  # set values are left alone


def test_app_that_stops_for_a_missing_secret_key_gets_one_and_goes_live(user, jobs, docker):
    from app.models import EnvironmentVariable

    svc_id, dep_id = _queued(user, jobs)
    real_run, runs = docker.run, []

    def run(args, **kw):
        if args[:2] == ["docker", "run"]:
            runs.append(args)
            result = real_run(args, **kw)
            docker.container_running = len(runs) > 1  # the first start crashes, the second one works
            return result
        if args[:2] == ["docker", "logs"] and len(runs) == 1:
            kw["on_line"]("2026-01-01T00:00:00Z django.core.exceptions.ImproperlyConfigured: "
                          "SECRET_KEY environment variable must be set.")
            return CommandResult(0)
        return real_run(args, **kw)

    docker.run = run
    assert pipeline.build_and_deploy(dep_id) == "live"
    assert len(runs) == 2
    with SessionLocal() as db:
        assert db.query(EnvironmentVariable).filter_by(service_id=svc_id, key="SECRET_KEY").one().is_secret
        logs = " ".join(ln.message for ln in db.query(LogLine).filter_by(deployment_id=dep_id))
    assert "SECRET_KEY was not set, so Rover generated a random value" in logs


@pytest.fixture
def alerts(monkeypatch):
    from app.services import email as email_svc
    monkeypatch.setattr(get_settings(), "alert_inbox", "ops@example.test")
    email_svc.OUTBOX.clear()
    return lambda: [m for m in email_svc.OUTBOX if m["To"] == "ops@example.test"]


def test_failed_deploy_emails_the_operator_with_user_and_reason(user, jobs, docker, alerts):
    docker.crash_on_run = True
    svc_id, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "failed"
    [mail] = alerts()
    assert mail["Subject"].startswith("[Rover error]") and "deploy failed" in mail["Subject"]
    text = mail.get_body(("plain",)).get_content()
    with SessionLocal() as db:
        from app.models import User
        owner = db.get(User, db.get(Deployment, dep_id).created_by_id)
    assert owner.email in text and dep_id in text and "Container exited" in text
    assert "Last log lines" not in text and "Traceback" not in text  # log lines stay in Rover
    html = mail.get_body(("html",)).get_content()
    assert "ERROR" in html and "<img" not in html  # no images to break
    assert f"/dashboard/services/{svc_id}" in text


def test_clean_deploy_sends_no_alert_but_warnings_do(user, jobs, docker, alerts, monkeypatch):
    _, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "live"
    assert alerts() == []
    with SessionLocal() as db:
        db.add(LogLine(service_id=db.get(Deployment, dep_id).service_id, deployment_id=dep_id, stream="build",
                       level="warn", message="==> SECRET_KEY was not set, so Rover generated a random value"))
        db.add(LogLine(service_id=db.get(Deployment, dep_id).service_id, deployment_id=dep_id, stream="build",
                       level="warn", message="npm WARN deprecated glob@7"))  # build noise never alerts
        db.commit()
    from app.services.ops_alerts import deployment_alert
    deployment_alert(dep_id)
    [mail] = alerts()
    text = mail.get_body(("plain",)).get_content()
    assert mail["Subject"].startswith("[Rover warning]") and "SECRET_KEY was not set" in text
    assert "npm WARN" not in text


def test_failed_service_start_emails_the_operator(user, jobs, docker, alerts):
    svc_id, dep_id = _queued(user, jobs)
    pipeline.build_and_deploy(dep_id)
    pipeline.lifecycle("stop_service", svc_id)
    docker_start = docker.run

    def crashing(args, **kw):
        res = docker_start(args, **kw)
        if args[:2] == ["docker", "start"]:
            docker.container_running = False
        return res
    docker.run = crashing
    assert pipeline.lifecycle("start_service", svc_id) == "failed"
    [mail] = alerts()
    assert "start failed" in mail["Subject"] and "Service failed to start" in mail.get_body(("plain",)).get_content()


def test_alert_email_failure_never_changes_the_deploy(user, jobs, docker, alerts, monkeypatch):
    from app.services import ops_alerts

    def boom(*a, **k):
        raise OSError("smtp down")
    monkeypatch.setattr(ops_alerts, "send_email", boom)
    docker.crash_on_run = True
    _, dep_id = _queued(user, jobs)
    assert pipeline.build_and_deploy(dep_id) == "failed"


def test_older_build_finishing_last_never_replaces_a_newer_live_deploy(user, jobs, docker):
    """A (older) is building when B (newer) is pushed; B goes live first. A must not take traffic back."""
    svc_id, first = _queued(user, jobs)
    real_run, state = docker.run, {"b": None}

    def run(args, **kw):
        if args[:2] == ["docker", "run"] and state["b"] is None:
            state["b"] = _deploy_again(user, svc_id)  # pushed while A is in progress: A is not queued, keeps going
            docker.built.clear()  # B is a new commit: it builds its own image
            docker.run = real_run
            assert pipeline.build_and_deploy(state["b"]) == "live"
            docker.run = run
        return real_run(args, **kw)
    docker.run = run
    assert pipeline.build_and_deploy(first) == "superseded"
    docker.run = real_run
    with SessionLocal() as db:
        svc, a, b = db.get(Service, svc_id), db.get(Deployment, first), db.get(Deployment, state["b"])
        assert svc.current_deployment_id == b.id and b.status == "live" and svc.status == "live"
        assert a.status == "superseded"
    route = Path(get_settings().traefik_routes_dir, "api-server.yml").read_text()
    assert state["b"][:8] in route and first[:8] not in route
    assert f"rover-svc-api-server-{first[:8]}" in docker.removed


def test_housekeeping_removes_dead_sessions_and_tokens_only(user):
    from app.models import EmailToken, UserSession
    from app.models.base import utcnow as now

    with SessionLocal() as db:
        uid = db.query(UserSession).first().user_id
        old = now() - timedelta(days=8)
        db.add_all([UserSession(user_id=uid, token_hash="a" * 64, expires_at=old),
                    UserSession(user_id=uid, token_hash="b" * 64, expires_at=now() + timedelta(days=5), revoked_at=old),
                    UserSession(user_id=uid, token_hash="c" * 64, expires_at=now() - timedelta(days=1)),  # grace
                    EmailToken(user_id=uid, purpose="reset_password", token_hash="d" * 64, expires_at=old),
                    EmailToken(user_id=uid, purpose="verify_email", token_hash="e" * 64,
                               expires_at=now() + timedelta(hours=1))])
        db.commit()
    removed = pipeline.prune_old_rows()
    assert removed["user_sessions"] == 2 and removed["email_tokens"] == 1
    with SessionLocal() as db:
        left = {s.token_hash for s in db.query(UserSession)}
        assert "c" * 64 in left and not {"a" * 64, "b" * 64} & left
        assert user["client"].get("/api/auth/session").json()["authenticated"]  # the live session still works
        tokens = {t.token_hash for t in db.query(EmailToken)}
        assert "e" * 64 in tokens and "d" * 64 not in tokens
