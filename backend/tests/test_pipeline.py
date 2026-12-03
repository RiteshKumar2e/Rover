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
            emit("#5 [3/5] RUN npm ci")
            emit("npm ERR! boom" if not self.build_ok else "#5 DONE 3.2s")
            return CommandResult(0 if self.build_ok else 1)
        if sub == "rm":
            self.removed.append(args[-1])
            return CommandResult(0)
        if sub == "stop":
            self.container_running = False
            return CommandResult(0)
        if sub in ("start", "restart"):
            self.container_running = True
            return CommandResult(0)
        if sub == "run":
            return CommandResult(0, "deadbeef")
        if sub == "inspect":
            running = self.container_running
            state = {"Status": "running" if running else "exited", "Running": running, "ExitCode": 0 if running else 1}
            return CommandResult(0, json.dumps(state) + "|2")
        if sub == "stats":
            return CommandResult(0, json.dumps({"CPUPerc": "3.0%", "MemUsage": "64MiB / 512MiB", "NetIO": "1kB / 2kB"}))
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
    assert "--cap-drop=ALL" in args and "--read-only" in args and "--memory=512m" in args
    assert "postgres://secret-value" not in " ".join(args)
    build = next(c for c in docker.calls if c[:2] == ["docker", "build"])
    assert any(a.startswith("id=rover_env,src=") for a in build)  # env via BuildKit secret


def test_second_deploy_supersedes_and_retires_old_container(user, jobs, docker):
    svc_id, first = _queued(user, jobs)
    pipeline.build_and_deploy(first)
    second = _deploy_again(user, svc_id)
    assert pipeline.build_and_deploy(second) == "live"
    with SessionLocal() as db:
        assert db.get(Deployment, first).status == "superseded"
        assert db.get(Service, svc_id).current_deployment_id == second
    assert f"rover-svc-api-server-{first[:8]}" in docker.removed


def test_build_failure_keeps_previous_version_live(user, jobs, docker):
    svc_id, first = _queued(user, jobs)
    pipeline.build_and_deploy(first)
    docker.build_ok = False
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
    docker.container_running = False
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
