"""Build & runtime plane jobs. Runs on worker hosts that own a Docker daemon.

Untrusted customer code only ever executes inside BuildKit builds and hardened runtime
containers; this process orchestrates them and reports state back to the control plane DB.
"""
from __future__ import annotations

import logging
import os
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Deployment, Domain, EnvironmentVariable, GitHubInstallation, LogLine, Service, ServiceMetric, WorkerJob
from app.models.base import utcnow
from app.security.crypto import decrypt
from app.services import state_machine as sm
from app.services.audit import notify
from app.services.quotas import instance_limits, record_usage, usage_report
from app.workers.logsink import LogSink
from rover_engine.builders import source
from rover_engine.builders.dockerfile_gen import (STATIC_NGINX_CONF, BuildSpec, BuildSpecError, env_file_for_build,
                                                  render_dockerfile)
from rover_engine.orchestration.docker_runtime import DockerEngine
from rover_engine.orchestration.runner import CommandCancelled, CommandTimeout, Runner, SubprocessRunner
from rover_engine.routing.traefik import dynamic_config
from rover_engine.runtimes.detect import DirectoryRepo, detect, detect_for_runtime
from rover_engine.runtimes.resolve import resolve
from rover_engine.security.profile import HardeningProfile, ResourceLimits

log = logging.getLogger("rover.worker")

# Swappable for tests.
RUNNER: Runner = SubprocessRunner()


class DeployCancelled(Exception):
    pass


def network_name(slug: str) -> str:
    return f"rover-net-{slug}"


def engine() -> DockerEngine:
    return DockerEngine(RUNNER)


def _attachments() -> list[str]:
    s = get_settings()
    return [c for c in (s.traefik_container, s.worker_container) if c]


def _env_for(db, service_id: str) -> tuple[dict[str, str], list[str]]:
    env, secrets = {}, []
    for ev in db.scalars(select(EnvironmentVariable).where(EnvironmentVariable.service_id == service_id)):
        value = decrypt(ev.value_encrypted)
        env[ev.key] = value
        if ev.is_secret:
            secrets.append(value)
    return env, secrets


def _hostnames(db, svc: Service) -> list[str]:
    rows = db.scalars(select(Domain).where(Domain.service_id == svc.id, Domain.deleted_at.is_(None),
                                           Domain.verified_at.is_not(None))).all()
    return [d.hostname for d in rows]


def write_route(svc_slug: str, hostnames: list[str], upstream: str | None) -> None:
    s = get_settings()
    routes = Path(s.traefik_routes_dir)
    routes.mkdir(parents=True, exist_ok=True)
    target = routes / f"{svc_slug}.yml"
    if upstream is None or not hostnames:
        target.unlink(missing_ok=True)
        return
    tls = s.deployment_url_scheme == "https"
    content = dynamic_config(svc_slug, hostnames, upstream, tls, s.traefik_cert_resolver or None)
    tmp = routes / f".{svc_slug}.yml.tmp"
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, target)  # atomic: Traefik never sees a half-written file


def http_health(host: str, port: int, path: str) -> tuple[bool, str]:
    url = f"http://{host}:{port}{path}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "rover-health"}), timeout=5) as r:
            return r.status < 500, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return e.code < 500, f"HTTP {e.code}"
    except Exception as e:  # connection refused while booting, etc.
        return False, type(e).__name__


def _set_job(job_id: str | None, **fields) -> None:
    if not job_id:
        return
    with SessionLocal() as db:
        job = db.get(WorkerJob, job_id)
        if job:
            for k, v in fields.items():
                setattr(job, k, v)
            db.commit()


def _move(dep_id: str, target: str, message: str = "") -> None:
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        sm.transition(db, dep, target, message)
        db.commit()


def _cancel_check(dep_id: str):
    last = {"t": 0.0, "v": False}

    def check() -> bool:
        if time.monotonic() - last["t"] > 2:
            with SessionLocal() as db:
                dep = db.get(Deployment, dep_id)
                last["v"] = bool(dep is None or dep.cancel_requested)
            last["t"] = time.monotonic()
        return last["v"]
    return check


def _github_status(dep: Deployment, svc: Service, state: str, description: str) -> None:
    repo = (dep.config_snapshot or {}).get("repo") or {}
    if repo.get("provider") != "github_app" or not dep.commit_sha or not get_settings().github_configured:
        return
    try:
        from app.services import github as gh

        with SessionLocal() as db:
            inst = db.get(GitHubInstallation, repo.get("installation_id") or "")
            if inst:
                gh.post_commit_status(inst.installation_id, repo["repo_full_name"], dep.commit_sha, state,
                                      description, f"{get_settings().app_url}/dashboard/services/{svc.id}")
    except Exception as exc:  # status updates are best effort
        log.warning("GitHub status update failed: %s", exc)


def _record_detection(service_id: str, snapshot: dict, detected, sha: str, changed: list) -> None:
    """Save the latest suggestion on the service and move non-overridden fields that followed it.
    A field the user edited while this build ran (no longer equal to the snapshot) is left alone."""
    from app.models import ServiceConfiguration

    with SessionLocal() as db:
        cfg = db.scalar(select(ServiceConfiguration).where(ServiceConfiguration.service_id == service_id))
        if cfg is None:
            return
        cfg.detection = detected.to_dict() if detected else None
        cfg.detected_commit_sha, cfg.detected_at = sha, utcnow()
        for name, old, new_value in changed:
            if getattr(cfg, name) in (old, "", "auto") and name not in (cfg.overridden_fields or []):
                setattr(cfg, name, new_value)
        db.commit()


def build_and_deploy(deployment_id: str, job_id: str | None = None) -> str:
    s = get_settings()
    with SessionLocal() as db:
        dep = db.get(Deployment, deployment_id)
        if dep is None or dep.status != sm.QUEUED:
            _set_job(job_id, status="skipped", finished_at=utcnow())
            return "skipped"
        if dep.region != s.region:  # misrouted job: never run a deploy outside its region
            sm.transition(db, dep, sm.FAILED, f"Worker for region {s.region} refused a job for region {dep.region}")
            db.commit()
            _set_job(job_id, status="failed", error="wrong region", finished_at=utcnow())
            return "failed"
        svc = db.get(Service, dep.service_id)
        if svc is None or svc.deleted_at is not None:
            sm.transition(db, dep, sm.CANCELLED, "Service was deleted")
            db.commit()
            return "cancelled"
        env, secrets = _env_for(db, svc.id)
        ram_mb, cpu_m = instance_limits(db, svc.organization_id)
        _, lines = usage_report(db, svc.organization_id)
        build_line = next((ln for ln in lines if ln.key == "build_minutes"), None)
        snapshot = dict(dep.config_snapshot or {})
        slug, svc_id, org_id = svc.slug, svc.id, svc.organization_id
        is_rollback = dep.rollback_of_id is not None
        db.commit()

    _set_job(job_id, status="running", started_at=utcnow(), attempts=1)
    deploy_log = LogSink(svc_id, deployment_id, "deploy", secrets)
    build_log = LogSink(svc_id, deployment_id, "build", secrets)
    should_cancel = _cancel_check(deployment_id)
    eng = engine()
    workdir = None
    new_container = f"rover-svc-{slug}-{deployment_id[:8]}"
    network = network_name(slug)
    build_started = None
    try:
        _move(deployment_id, sm.PREPARING, "Picked up by build worker")
        deploy_log("Preparing deployment")
        image_ref = None
        if is_rollback:
            with SessionLocal() as db:
                image_ref = db.get(Deployment, deployment_id).image_ref
            deploy_log(f"Rollback: reusing image {image_ref}; no build needed")
        else:
            repo = snapshot.get("repo") or {}
            token = None
            if repo.get("provider") == "github_app":
                from app.services import github as gh

                with SessionLocal() as db:
                    inst = db.get(GitHubInstallation, repo.get("installation_id") or "")
                    if inst is None:
                        raise RuntimeError("GitHub installation is no longer linked")
                    token = gh.installation_token(inst.installation_id)
            Path(s.worker_work_dir).mkdir(parents=True, exist_ok=True)
            workdir = tempfile.mkdtemp(prefix=f"{slug}-", dir=s.worker_work_dir)
            checkout_dir = os.path.join(workdir, "src")
            with SessionLocal() as db:
                branch, want_sha = db.get(Deployment, deployment_id).branch, db.get(Deployment, deployment_id).commit_sha
            build_log(f"Cloning {repo.get('repo_full_name')} ({branch})")
            sha = source.checkout(RUNNER, repo["clone_url"], branch, checkout_dir, commit_sha=want_sha,
                                  on_line=build_log, token=token, should_cancel=should_cancel)
            message = source.head_commit_message(RUNNER, checkout_dir)
            with SessionLocal() as db:
                d = db.get(Deployment, deployment_id)
                d.commit_sha, d.commit_message = sha, d.commit_message or message
                db.commit()
            build_log(f"Checked out commit {sha[:12]}")

            context = os.path.normpath(os.path.join(checkout_dir, snapshot.get("root_directory") or ""))
            if not context.startswith(os.path.normpath(checkout_dir)) or not os.path.isdir(context):
                raise RuntimeError(f"Root directory '{snapshot.get('root_directory')}' not found in repository")

            saved_runtime = snapshot.get("runtime") or "auto"
            repo_view = DirectoryRepo(context)
            detected = detect(repo_view)
            if saved_runtime not in ("auto",) and (detected is None or detected.runtime != saved_runtime):
                # The service is pinned to another runtime: suggest commands for that runtime instead.
                detected = detect_for_runtime(repo_view, saved_runtime) or detected
            if saved_runtime == "auto" and detected is None:
                raise RuntimeError("Could not detect a runtime. Add a Dockerfile or choose a runtime explicitly.")
            if detected is not None and not detected.supported and saved_runtime in ("auto", detected.runtime):
                raise RuntimeError(" ".join(detected.notes) or f"Runtime {detected.runtime} is not supported")
            resolution = resolve(snapshot, snapshot.get("overridden_fields"), snapshot.get("detection"),
                                 detected.to_dict() if detected else None)
            snapshot.update(resolution.config)
            runtime = snapshot.get("runtime") or "auto"
            if runtime == "auto":
                raise RuntimeError("Could not determine the runtime. Choose one in the service settings.")
            if detected:
                build_log(f"Detected {detected.runtime}" + (f" ({detected.framework})" if detected.framework else "")
                          + f" from {', '.join(detected.evidence[:4]) or 'repository files'}; confidence {detected.confidence}")
                for note in detected.notes:
                    build_log(f"Note: {note}", "warn")
            for name, old, new_value in resolution.changed:
                build_log(f"Updated {name.replace('_', ' ')} from the latest detection: {old!r} -> {new_value!r}")
            for name in resolution.kept_overrides:
                build_log(f"Using your {name.replace('_', ' ')} override (detection suggests something else)")
            _record_detection(svc_id, snapshot, detected, sha, resolution.changed)
            snapshot["detection"] = detected.to_dict() if detected else None
            snapshot["runtime"] = runtime
            port = int(snapshot.get("port") or 10000)
            if runtime == "static":
                port = 8080
            elif runtime == "docker" and detected and detected.runtime == "docker" and snapshot.get("port") in (None, 10000):
                port = detected.port
            snapshot["port"] = port

            if runtime == "docker":
                dockerfile = os.path.normpath(os.path.join(context, snapshot.get("dockerfile_path") or "Dockerfile"))
                if not dockerfile.startswith(context) or not os.path.isfile(dockerfile):
                    raise RuntimeError(f"Dockerfile '{snapshot.get('dockerfile_path')}' not found")
            else:
                spec = BuildSpec(runtime=runtime, build_command=snapshot.get("build_command") or "",
                                 start_command=snapshot.get("start_command") or "",
                                 publish_directory=snapshot.get("publish_directory") or "",
                                 language_version=detected.language_version if detected and detected.runtime == runtime else None,
                                 port=port)
                dockerfile = os.path.join(workdir, "Dockerfile.rover")
                Path(dockerfile).write_text(render_dockerfile(spec), encoding="utf-8")
                if runtime == "static":
                    os.makedirs(os.path.join(context, ".rover"), exist_ok=True)
                    Path(context, ".rover", "nginx.conf").write_text(STATIC_NGINX_CONF, encoding="utf-8")
            env_file = os.path.join(workdir, "build.env")
            fd = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(env_file_for_build(env))

            with SessionLocal() as db:
                d = db.get(Deployment, deployment_id)
                d.config_snapshot = snapshot
                db.commit()
            _move(deployment_id, sm.BUILDING, f"Building {runtime} image")
            image_ref = f"{s.image_prefix}/{slug}:{deployment_id[:12]}"
            remaining = s.build_timeout_seconds
            if build_line and build_line.limit not in (-1, None) and build_line.used is not None:
                remaining = max(60, min(remaining, int((build_line.limit - build_line.used) * 60)))
            build_started = time.monotonic()
            eng.build_image(context, dockerfile, image_ref, on_line=build_log, build_env_file=env_file,
                            timeout=remaining, should_cancel=should_cancel)
            build_log.flush()
            with SessionLocal() as db:
                record_usage(db, org_id, "build_seconds", int(time.monotonic() - build_started),
                             service_id=svc_id, deployment_id=deployment_id)
                d = db.get(Deployment, deployment_id)
                d.image_ref = image_ref
                db.commit()
            build_started = None
            build_log("Build finished")

        if should_cancel():
            raise DeployCancelled()
        _move(deployment_id, sm.DEPLOYING, "Starting container")
        port = int(snapshot.get("port") or 10000)
        profile = HardeningProfile(limits=ResourceLimits(memory_mb=ram_mb, cpu_millicores=cpu_m),
                                   network=network, oci_runtime=s.oci_runtime or None)
        if snapshot.get("runtime") == "static":
            profile.tmpfs_paths = ("/tmp", "/var/cache/nginx", "/var/run")
        eng.ensure_network(network, _attachments())
        eng.remove_container(new_container)
        run_env = {**env, "PORT": str(port), "ROVER_SERVICE": slug, "ROVER_DEPLOYMENT_ID": deployment_id}
        deploy_log(f"Starting container (memory {ram_mb} MB, cpu {cpu_m / 1000:.2f})")
        eng.run_container(name=new_container, image_ref=image_ref, env=run_env, service_slug=slug,
                          profile=profile, labels={"rover.deployment": deployment_id}, on_line=deploy_log)
        with SessionLocal() as db:
            d = db.get(Deployment, deployment_id)
            d.container_id = new_container
            db.commit()

        health_path = snapshot.get("health_check_path") or "/"
        deadline = time.monotonic() + s.health_check_timeout_seconds
        deploy_log(f"Waiting for the app to respond on port {port} at {health_path}")
        healthy, detail = False, ""
        while time.monotonic() < deadline:
            if should_cancel():
                raise DeployCancelled()
            state = eng.inspect_state(new_container)
            if state is None or state.get("Status") in ("exited", "dead"):
                eng.logs_since(new_container, None, deploy_log)
                raise RuntimeError(f"Container exited (code {state.get('ExitCode') if state else '?'}) during startup")
            healthy, detail = http_health(new_container, port, health_path)
            if healthy:
                break
            time.sleep(2)
        if not healthy:
            eng.logs_since(new_container, None, deploy_log)
            raise RuntimeError(f"Health check failed after {s.health_check_timeout_seconds}s ({detail}). "
                               f"Make sure the app listens on 0.0.0.0:$PORT ({port}).")
        deploy_log(f"Health check passed ({detail})")

        with SessionLocal() as db:
            svc = db.get(Service, svc_id)
            write_route(slug, _hostnames(db, svc), f"http://{new_container}:{port}")
            previous = db.get(Deployment, svc.current_deployment_id) if svc.current_deployment_id else None
            if previous and previous.status == sm.LIVE:
                sm.transition(db, previous, sm.SUPERSEDED, f"Replaced by deployment {deployment_id[:8]}")
            svc.current_deployment_id = deployment_id
            svc.status = "live"
            svc.container_started_at = utcnow()
            dep = db.get(Deployment, deployment_id)
            sm.transition(db, dep, sm.LIVE, "Deployment is live")
            db.commit()
            old_container = previous.container_id if previous else None
        if old_container and old_container != new_container:
            eng.remove_container(old_container)
            deploy_log(f"Retired previous container {old_container}")
        deploy_log("Your service is live")
        _set_job(job_id, status="succeeded", finished_at=utcnow())
        _finish_notify(deployment_id, "live")
        return "live"

    except (DeployCancelled, CommandCancelled):
        eng.remove_container(new_container)
        _fail(deployment_id, svc_id, sm.CANCELLED, "Cancelled by user", job_id)
        return "cancelled"
    except (CommandTimeout, BuildSpecError, Exception) as exc:  # noqa: BLE001 - report every failure
        log.exception("deployment %s failed", deployment_id)
        eng.remove_container(new_container)
        _fail(deployment_id, svc_id, sm.FAILED, str(exc)[:1000] or type(exc).__name__, job_id)
        return "failed"
    finally:
        if build_started is not None:
            with SessionLocal() as db:
                record_usage(db, org_id, "build_seconds", int(time.monotonic() - build_started),
                             service_id=svc_id, deployment_id=deployment_id)
                db.commit()
        build_log.flush()
        deploy_log.flush()
        if workdir:
            shutil.rmtree(workdir, ignore_errors=True)


def _fail(deployment_id: str, svc_id: str, target: str, message: str, job_id: str | None) -> None:
    with SessionLocal() as db:
        dep = db.get(Deployment, deployment_id)
        if dep and dep.status in sm.IN_PROGRESS:
            sm.transition(db, dep, target, message)
            if target == sm.FAILED:
                db.add(LogLine(service_id=svc_id, deployment_id=deployment_id, stream="deploy", level="error",
                               message=f"Deployment failed: {message}"))
        svc = db.get(Service, svc_id)
        if svc and svc.status == "deploying":
            # A previous live container keeps serving traffic when a new deploy fails.
            svc.status = "live" if svc.current_deployment_id else ("failed" if target == sm.FAILED else "created")
        db.commit()
    _set_job(job_id, status="failed" if target == sm.FAILED else "cancelled", error=message, finished_at=utcnow())
    _finish_notify(deployment_id, target)


def _finish_notify(deployment_id: str, outcome: str) -> None:
    with SessionLocal() as db:
        dep = db.get(Deployment, deployment_id)
        svc = db.get(Service, dep.service_id) if dep else None
        if not dep or not svc:
            return
        if dep.created_by_id and outcome in (sm.LIVE, sm.FAILED):
            notify(db, dep.created_by_id, f"deploy.{outcome}",
                   f"{svc.name}: deploy {'succeeded' if outcome == sm.LIVE else 'failed'}",
                   dep.error_message or "", org_id=svc.organization_id, link=f"/dashboard/services/{svc.id}")
            db.commit()
        _github_status(dep, svc, "success" if outcome == sm.LIVE else ("failure" if outcome == sm.FAILED else "error"),
                       {"live": "Deployed on Rover", "failed": "Deploy failed"}.get(outcome, "Deploy cancelled"))


# ---- lifecycle -------------------------------------------------------------------------
def _current_container(db, svc: Service) -> str | None:
    dep = db.get(Deployment, svc.current_deployment_id) if svc.current_deployment_id else None
    return dep.container_id if dep else None


def lifecycle(kind: str, service_id: str, job_id: str | None = None) -> str:
    eng = engine()
    with SessionLocal() as db:
        svc = db.get(Service, service_id)
        if svc is None:
            return "missing"
        name = _current_container(db, svc)
        sink = LogSink(svc.id, svc.current_deployment_id, "deploy")
        ok = True
        if kind == "stop_service" and name:
            eng.stop_container(name)
            write_route(svc.slug, [], None)
            svc.status = "stopped"
            sink("Service stopped")
        elif kind == "start_service" and name:
            ok = eng.start_container(name)
            if ok:
                write_route(svc.slug, _hostnames(db, svc), f"http://{name}:{_port(db, svc)}")
                svc.status, svc.container_started_at = "live", utcnow()
            sink("Service started" if ok else "Service failed to start", None if ok else "error")
        elif kind == "restart_service" and name:
            ok = eng.restart_container(name)
            if ok:
                svc.container_started_at = utcnow()
            sink("Service restarted" if ok else "Restart failed", None if ok else "error")
        elif kind == "delete_service":
            if name:
                eng.remove_container(name)
            write_route(svc.slug.split("-deleted-")[0], [], None)
            eng.remove_network(network_name(svc.slug.split("-deleted-")[0]), _attachments())
        db.commit()
        sink.flush()
    _set_job(job_id, status="succeeded" if ok else "failed", finished_at=utcnow())
    return "ok" if ok else "failed"


def _port(db, svc: Service) -> int:
    dep = db.get(Deployment, svc.current_deployment_id)
    return int((dep.config_snapshot or {}).get("port") or 10000)


def sync_routes(service_id: str) -> None:
    with SessionLocal() as db:
        svc = db.get(Service, service_id)
        if svc is None or svc.status != "live":
            return
        name = _current_container(db, svc)
        if name:
            write_route(svc.slug, _hostnames(db, svc), f"http://{name}:{_port(db, svc)}")


# ---- runtime agent sweep: logs, metrics, health, metered usage ----------------------------
SWEEP_INTERVAL = 30


def runtime_sweep() -> None:
    eng = engine()
    with SessionLocal() as db:
        services = db.scalars(select(Service).where(Service.status.in_(("live", "failed")),
                                                    Service.deleted_at.is_(None),
                                                    Service.region == get_settings().region,  # only this host's region
                                                    Service.current_deployment_id.is_not(None))).all()
        targets = [(s.id, s.organization_id, s.current_deployment_id) for s in services]
    for svc_id, org_id, dep_id in targets:
        try:
            _sweep_one(eng, svc_id, org_id, dep_id)
        except Exception:
            log.exception("runtime sweep failed for %s", svc_id)


def _sweep_one(eng: DockerEngine, svc_id: str, org_id: str, dep_id: str) -> None:
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        name = dep.container_id if dep else None
        if not name:
            return
        port = int((dep.config_snapshot or {}).get("port") or 10000)
        health_path = (dep.config_snapshot or {}).get("health_check_path") or "/"
        last_metric = db.scalar(select(ServiceMetric).where(ServiceMetric.service_id == svc_id)
                                .order_by(ServiceMetric.ts.desc()).limit(1))
        last_log = db.scalar(select(LogLine.ts).where(LogLine.service_id == svc_id, LogLine.stream == "runtime")
                             .order_by(LogLine.id.desc()).limit(1))
    state = eng.inspect_state(name)
    running = bool(state and state.get("Running"))
    stats = eng.stats(name) if running else None
    healthy = http_health(name, port, health_path)[0] if running else False

    sink = LogSink(svc_id, dep_id, "runtime")
    since = None
    if last_log is not None:
        since = (last_log if last_log.tzinfo else last_log.replace(tzinfo=utcnow().tzinfo)) + timedelta(milliseconds=1)
        since = since.isoformat()

    def on_line(raw: str) -> None:
        ts_text, _, msg = raw.partition(" ")
        sink(msg or raw)

    if state is not None:
        eng.logs_since(name, since, on_line)
    sink.flush()

    now = utcnow()
    with SessionLocal() as db:
        db.add(ServiceMetric(service_id=svc_id, ts=now, healthy=healthy if running else None,
                             cpu_percent=stats.cpu_percent if stats else None,
                             memory_bytes=stats.memory_bytes if stats else None,
                             memory_limit_bytes=stats.memory_limit_bytes if stats else None,
                             net_rx_bytes=stats.net_rx_bytes if stats else None,
                             net_tx_bytes=stats.net_tx_bytes if stats else None,
                             restart_count=state.get("RestartCount") if state else None))
        if running and last_metric is not None:
            prev = last_metric.ts if last_metric.ts.tzinfo else last_metric.ts.replace(tzinfo=now.tzinfo)
            elapsed = min(int((now - prev).total_seconds()), SWEEP_INTERVAL * 2)
            record_usage(db, org_id, "instance_seconds", elapsed, service_id=svc_id)
        svc = db.get(Service, svc_id)
        if svc.status == "live" and state is not None and not running:
            svc.status = "failed"
        elif svc.status == "failed" and running and healthy:
            svc.status = "live"
        db.commit()


def reconcile_deleted() -> None:
    """Remove containers of services deleted while the queue was unavailable."""
    with SessionLocal() as db:
        rows = db.execute(select(Service, Deployment.container_id).join(
            Deployment, Deployment.id == Service.current_deployment_id).where(
            Service.deleted_at.is_not(None), Service.status == "deleted",
            Service.region == get_settings().region)).all()
    eng = engine()
    for svc, container in rows:
        if container and eng.inspect_state(container) is not None:
            eng.remove_container(container)
