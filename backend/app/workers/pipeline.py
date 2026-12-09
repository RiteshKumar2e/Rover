"""Build & runtime plane jobs. Runs on worker hosts that own a Docker daemon.

Untrusted customer code only ever executes inside BuildKit builds and hardened runtime
containers; this process orchestrates them and reports state back to the control plane DB.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets as token_source
import shutil
import tempfile
import threading
import time
from collections import deque
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal, with_db_retry
from app.models import Deployment, Domain, EnvironmentVariable, GitHubInstallation, LogLine, Service, ServiceMetric, WorkerJob
from app.models.base import utcnow
from app.security.crypto import decrypt, encrypt
from app.services import state_machine as sm
from app.services.audit import audit, notify
from app.services.ops_alerts import deployment_alert, service_alert
from app.services.quotas import instance_limits, record_usage, usage_report
from app.services.edge import generated_cert_status
from app.workers.logsink import LogSink
from rover_engine.builders import source
from rover_engine.builders.dockerfile_gen import (SPA_SERVER_PATH, SPA_SERVER_SOURCE, BuildSpec, BuildSpecError,
                                                  env_file_for_build, render_dockerfile)
from rover_engine.orchestration.docker_runtime import DockerEngine
from rover_engine.orchestration.runner import CommandCancelled, CommandTimeout, Runner, SubprocessRunner
from rover_engine.routing.traefik import dynamic_config, redirect_config
from rover_engine.runtime import DockerRuntimeAdapter, RuntimeOperationError
from rover_engine.runtime.docker_adapter import probe_http
from rover_engine.runtimes.detect import (DirectoryRepo, detect, fast_install, install_layer_files, python_web_plan, detect_for_runtime, explain_command_not_found,
                                         find_js_workspace_root, missing_build_cli, node_install_command,
                                         node_install_step, pinned_package_manager)
from rover_engine.runtimes.resolve import resolve
from rover_engine.security.profile import HardeningProfile, ResourceLimits

log = logging.getLogger("rover.worker")

# Swappable for tests.
RUNNER: Runner = SubprocessRunner()


class DeployCancelled(Exception):
    pass


# Image builds are the heavy part (CPU, RAM, disk); limit how many run at once on this host.
_BUILD_SLOTS = threading.BoundedSemaphore(get_settings().max_concurrent_builds)


def host_cpu_millicores() -> int | None:
    """The Docker host's CPU count in millicores, or None when it cannot be read."""
    try:
        res = RUNNER.run(["docker", "info", "--format", "{{.NCPU}}"], capture=True, timeout=10)
        cpus = int((res.output or "").strip() or 0) if res.returncode == 0 else 0
    except Exception:  # noqa: BLE001 - never block a deploy on this
        return None
    return cpus * 1000 or None


def host_status() -> dict:
    """Facts about this worker host, read from the Docker daemon. Reported in the worker heartbeat."""
    out: dict = {"docker": False, "docker_version": None, "memory_total_bytes": None, "cpus": None,
                 "containers_running": None, "service_containers": None, "tunnel_containers": None,
                 "build_slots": get_settings().max_concurrent_builds,
                 "builds_running": get_settings().max_concurrent_builds - _BUILD_SLOTS._value,  # noqa: SLF001
                 "error": None}
    try:
        info = RUNNER.run(["docker", "info", "--format", "{{.ServerVersion}}|{{.MemTotal}}|{{.NCPU}}|{{.ContainersRunning}}"],
                          capture=True, timeout=10)
        if info.returncode != 0:
            out["error"] = (info.output or "docker info failed").strip()[:300]
            return out
        version, mem, cpus, running = (info.output.strip().split("|") + ["", "", "", ""])[:4]
        out.update(docker=True, docker_version=version, memory_total_bytes=int(mem or 0) or None,
                   cpus=int(cpus or 0) or None, containers_running=int(running or 0))
        names = RUNNER.run(["docker", "ps", "--format", "{{.Names}}"], capture=True, timeout=10).output.split()
        out["service_containers"] = sum(n.startswith("rover-svc-") for n in names)
        out["tunnel_containers"] = sum(n.startswith("rover-tunnel-") for n in names)
    except Exception as exc:  # docker CLI missing or daemon down: report, never crash the worker
        out["error"] = str(exc)[:300]
    return out


def network_name(slug: str) -> str:
    return f"rover-net-{slug}"


def engine() -> DockerEngine:
    s = get_settings()
    return DockerEngine(RUNNER, builder=s.build_builder or None, builder_memory=s.build_memory,
                        builder_cpus=s.build_cpus, registry=s.build_registry or None,
                        registry_port=s.build_registry_port, registry_password=registry_password())


def registry_password() -> str:
    """The build registry's password, derived from the server secret (nothing extra to configure)."""
    return hmac.new(get_settings().secret_key.encode(), b"rover-build-registry", hashlib.sha256).hexdigest()


# Signing keys an app only needs to be random and stable (Django's SECRET_KEY and the like). When one is missing,
# Rover makes one up instead of failing the deploy, like Render's generateValue. Keys for outside services
# (STRIPE_SECRET_KEY, AWS_SECRET_ACCESS_KEY ...) are never invented: a random one would only fail later.
_GENERATED_SECRET_RE = re.compile(
    r"^(?:(?:DJANGO|APP|SITE|CRON|SESSION|JWT|SIGNING|CSRF|FLASK|AUTH|WEBHOOK)_)?SECRET(?:_KEY)?$")
_SECRET_NAME_IN_TEXT_RE = re.compile(r"\b([A-Z0-9_]*SECRET[A-Z0-9_]*)\b")


def provide_secret_keys(svc_id: str, names: list[str], env: dict[str, str], sinks: list[LogSink]) -> list[str]:
    """Generate, save (encrypted, as a secret) and use a random value for each missing signing-key variable in
    ``names``. Saved under Environment, so the value stays the same on later deploys (sessions survive)."""
    wanted = [n for n in dict.fromkeys(names) if _GENERATED_SECRET_RE.match(n) and not env.get(n)]
    if not wanted:
        return []
    with SessionLocal() as db:
        svc = db.get(Service, svc_id)
        for name in wanted:
            value = token_source.token_urlsafe(50)
            ev = db.scalar(select(EnvironmentVariable).where(EnvironmentVariable.service_id == svc_id,
                                                             EnvironmentVariable.key == name))
            if ev is None:
                ev = EnvironmentVariable(service_id=svc_id, key=name, value_encrypted="")
                db.add(ev)
            ev.value_encrypted, ev.is_secret = encrypt(value), True
            env[name] = value
            for sink in sinks:  # never print the new value in build, deploy or runtime logs
                sink.secrets = sorted({*sink.secrets, value}, key=len, reverse=True)
        audit(db, "env.generated", org_id=svc.organization_id if svc else None, target_type="service",
              target_id=svc_id, keys=wanted)
        db.commit()
    return wanted


def _generated_warning(names: list[str]) -> str:
    joined = ", ".join(names)
    return (f"{joined} {'was' if len(names) == 1 else 'were'} not set, so Rover generated a random value and saved "
            f"it as a secret under Environment (it stays the same on later deploys). Replace it there if the app "
            "must share it with another system.")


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
    # The generated <slug>.<base> is derived from the current DEPLOYMENT_BASE_DOMAIN, so changing the
    # platform domain (e.g. localhost -> riteshkr.xyz) re-routes existing services on their next sync.
    generated = f"{svc.slug}.{get_settings().deployment_base_domain}".lower()
    hosts = [d.hostname for d in rows]
    return hosts if generated in hosts else [generated, *hosts]


def write_route(svc_slug: str, hostnames: list[str], upstream: str | None) -> None:
    s = get_settings()
    routes = Path(s.traefik_routes_dir)
    routes.mkdir(parents=True, exist_ok=True)
    target = routes / f"{svc_slug}.yml"
    if upstream is None or not hostnames:
        target.unlink(missing_ok=True)
        return
    tls = s.deployment_url_scheme == "https" and not s.edge_tls_terminated
    content = dynamic_config(svc_slug, hostnames, upstream, tls, s.traefik_cert_resolver or None)
    tmp = routes / f".{svc_slug}.yml.tmp"
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, target)  # atomic: Traefik never sees a half-written file


def _read_json(folder: str | None, name: str) -> dict:
    try:
        with open(os.path.join(folder or "", name), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


BUILD_KEY_LABEL = "rover.build-key"


def build_key(secret: str, commit_sha: str, dockerfile: bytes, build_env: bytes, context: str) -> str:
    """Identifies everything a build's output depends on: the commit, the generated Dockerfile (runtime,
    commands, versions, package manager), the build-time variables and the build folder. Keyed with the
    server secret so the label never reveals anything about the variables."""
    mac = hmac.new(secret.encode(), digestmod=hashlib.sha256)
    for part in (commit_sha.encode(), dockerfile, build_env, context.encode()):
        mac.update(len(part).to_bytes(8, "big") + part)
    return mac.hexdigest()[:40]


# Variables that can change what a build produces: front-end values baked into the bundle and toolchain settings.
_BUILD_VAR_RE = re.compile(
    r"^(VITE_|NEXT_PUBLIC_|REACT_APP_|VUE_APP_|NUXT_PUBLIC_|PUBLIC_|EXPO_PUBLIC_|GATSBY_|NG_|STORYBOOK_|"
    r"NODE_|NPM_|YARN_|PNPM_|BUN_|COREPACK_|PIP_|PYTHON|UV_|POETRY_|PIPENV_|GO|CGO_|CARGO_|RUST|JAVA_|MAVEN_|"
    r"GRADLE_|BUILD_|CI$)", re.IGNORECASE)
# Frameworks whose build may read any variable (server-rendered or statically generated pages).
_READS_ALL_VARS_AT_BUILD = {"next", "nuxt", "astro", "sveltekit", "remix", "gatsby"}


def build_env_for_key(env: dict[str, str], runtime: str, framework: str | None, commands: str) -> dict[str, str]:
    """The part of the service's variables that decides whether an earlier image can be reused.

    A variable only the running app reads (SECRET_KEY, DATABASE_URL, an API key) does not change the image, so
    adding or changing one redeploys the existing image in seconds instead of rebuilding it. The build still
    sees every variable; this only decides reuse. Dockerfile builds and frameworks that may read any variable
    while building count them all, and so does any variable the build command names."""
    if runtime == "docker" or (framework or "") in _READS_ALL_VARS_AT_BUILD:
        return env
    return {k: v for k, v in env.items() if _BUILD_VAR_RE.match(k) or re.search(rf"\b{re.escape(k)}\b", commands)}


def http_health(host: str, port: int, path: str, host_header: str | None = None) -> tuple[bool, str]:
    # never follows redirects (see probe_http)
    return probe_http(f"http://{host}:{port}{path}", host_header=host_header)


def _set_job(job_id: str | None, **fields) -> None:
    if not job_id:
        return

    def write() -> None:
        with SessionLocal() as db:
            job = db.get(WorkerJob, job_id)
            if job:
                for k, v in fields.items():
                    setattr(job, k, v)
                db.commit()
    with_db_retry(write)


def _move(dep_id: str, target: str, message: str = "") -> None:
    def write() -> None:
        with SessionLocal() as db:
            dep = db.get(Deployment, dep_id)
            sm.transition(db, dep, target, message)
            db.commit()
    with_db_retry(write)


def _cancel_check(dep_id: str):
    last = {"t": 0.0, "v": False}

    def check() -> bool:
        if time.monotonic() - last["t"] > 2:
            last["t"] = time.monotonic()
            try:
                with SessionLocal() as db:
                    dep = db.get(Deployment, dep_id)
                    last["v"] = bool(dep is None or dep.cancel_requested)
            except Exception as exc:  # noqa: BLE001 - a failed cancel poll must never fail the build itself
                log.warning("cancel check for %s skipped: %s", dep_id, str(exc)[:160])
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


class NewerDeploymentLive(Exception):
    """A deploy created after this one is already serving: this older one must not take traffic back."""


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
        deploy_log.step("Preparing deployment")
        image_ref = None
        if is_rollback:
            with SessionLocal() as db:
                image_ref = db.get(Deployment, deployment_id).image_ref
            if not image_ref or not eng.image_exists(image_ref):
                raise RuntimeError(f"The image of that deployment ({image_ref}) is no longer on this worker (only the "
                                   f"newest {s.image_retention} images per service are kept). Redeploy its commit instead.")
            deploy_log.step(f"Rollback: reusing image {image_ref}; no build needed")
        else:
            repo = snapshot.get("repo") or {}
            token = None
            if repo.get("provider") == "github_app":
                from app.services import github as gh

                with SessionLocal() as db:
                    inst = db.get(GitHubInstallation, repo.get("installation_id") or "")
                    dep_org = db.get(Deployment, deployment_id).organization_id
                    if inst is None or inst.organization_id != dep_org:
                        raise RuntimeError("This service's GitHub connection was removed. Connect GitHub again "
                                           "and reselect the repository.")
                    if inst.suspended_at is not None:
                        raise RuntimeError(f"The Rover GitHub App is suspended on {inst.account_login}.")
                    gh_installation = inst.installation_id
                # Minted per build, scoped to this one repository, read-only, expires within the hour. GitHub only
                # mints it if the installation still has access, so revoked access fails here, before cloning.
                try:
                    token = gh.installation_token(gh_installation, repository=repo.get("repo_full_name"))
                except gh.GitHubError as exc:
                    raise RuntimeError(str(exc)) from exc
            Path(s.worker_work_dir).mkdir(parents=True, exist_ok=True)
            workdir = tempfile.mkdtemp(prefix=f"{slug}-", dir=s.worker_work_dir)
            checkout_dir = os.path.join(workdir, "src")
            with SessionLocal() as db:
                branch, want_sha = db.get(Deployment, deployment_id).branch, db.get(Deployment, deployment_id).commit_sha
            build_log.step(f"Cloning {repo.get('repo_full_name')} ({branch})")
            sha = source.checkout(RUNNER, repo["clone_url"], branch, checkout_dir, commit_sha=want_sha,
                                  on_line=build_log, token=token, should_cancel=should_cancel)
            message = source.head_commit_message(RUNNER, checkout_dir)
            with SessionLocal() as db:
                d = db.get(Deployment, deployment_id)
                d.commit_sha, d.commit_message = sha, d.commit_message or message
                db.commit()
            build_log.step(f"Checked out commit {sha[:12]}")

            context = os.path.normpath(os.path.join(checkout_dir, snapshot.get("root_directory") or ""))
            build_context = context  # a monorepo member is built from its workspace root (see below)
            if not context.startswith(os.path.normpath(checkout_dir)) or not os.path.isdir(context):
                raise RuntimeError(f"Root directory '{snapshot.get('root_directory')}' not found in repository")
            root_dir = (snapshot.get("root_directory") or "").strip("/")
            if (root_dir and snapshot.get("runtime") in ("node", "auto")
                    and not os.path.isfile(os.path.join(context, "package.json"))
                    and os.path.isfile(os.path.join(checkout_dir, "package.json"))):
                # e.g. Next.js' "app/" folder chosen as the root: the project (package.json) is one level up.
                raise RuntimeError(f"Root directory '{root_dir}' has no package.json, but the repository root does. "
                                   "Clear Root directory in Settings (the project root is the repository root), "
                                   "then redeploy.")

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
                build_log.step(f"Detected {detected.runtime}" + (f" ({detected.framework})" if detected.framework else "")
                          + f" from {', '.join(detected.evidence[:4]) or 'repository files'}; confidence {detected.confidence}")
                for note in detected.notes:
                    build_log.step(f"Note: {note}", "warn")
            for name, old, new_value in resolution.changed:
                build_log.step(f"Updated {name.replace('_', ' ')} from the latest detection: {old!r} -> {new_value!r}")
            for name in resolution.kept_overrides:
                build_log.step(f"Using your {name.replace('_', ' ')} override (detection suggests something else)")
            _record_detection(svc_id, snapshot, detected, sha, resolution.changed)
            snapshot["detection"] = detected.to_dict() if detected else None
            snapshot["runtime"] = runtime
            port = int(snapshot.get("port") or 10000)
            if runtime == "docker" and detected and detected.runtime == "docker" and snapshot.get("port") in (None, 10000):
                port = detected.port
            snapshot["port"] = port

            if runtime == "docker":
                dockerfile = os.path.normpath(os.path.join(context, snapshot.get("dockerfile_path") or "Dockerfile"))
                if not dockerfile.startswith(context) or not os.path.isfile(dockerfile):
                    raise RuntimeError(f"Dockerfile '{snapshot.get('dockerfile_path')}' not found")
            else:
                install_cmd, app_dir, pm_repo, install_files = "", "", repo_view, ()
                if runtime == "node":
                    # A workspace member (apps/web of a pnpm/npm/yarn monorepo) needs the workspace root's
                    # lockfile and packages/*: build from the root, run in the member folder.
                    ws_root = find_js_workspace_root(checkout_dir, context)
                    install_root = ws_root or context
                    if ws_root:
                        build_context = ws_root
                        app_dir = os.path.relpath(context, ws_root).replace(os.sep, "/")
                    pm_repo = DirectoryRepo(install_root)  # a workspace pins its package manager at the root
                    pm, install, lockfile = node_install_command(pm_repo)
                    build_cmd = snapshot.get("build_command") or ""
                    install_cmd = fast_install(node_install_step(build_cmd, install) or "")
                    install_files = install_layer_files(install_root) if install_cmd and not ws_root else ()
                    pkg, ws_pkgs = _read_json(context, "package.json"), ((_read_json(ws_root, "package.json"),) if ws_root else ())
                    runs_build_script = bool(re.search(r"\b(npm\s+run|pnpm(\s+run)?|yarn(\s+run)?|bun\s+run)\s+build\b", build_cmd))
                    missing = missing_build_cli(pkg, *ws_pkgs) if runs_build_script else None
                    if missing:
                        raise RuntimeError(f"The build script runs `{missing[0]}`, but package.json does not declare "
                                           f"`{missing[1]}` in dependencies or devDependencies, so no install can provide it. "
                                           f"Add it (e.g. npm install {missing[1]}), commit the lockfile and redeploy.")
                    build_log.step(
                        f"Node.js build: framework {detected.framework if detected and detected.framework else 'none detected'}; "
                        f"package manager {pm} ({lockfile or 'no lockfile'})"
                        + (f"; workspace root {os.path.relpath(ws_root, checkout_dir).replace(os.sep, '/')}, app {app_dir}" if ws_root else "")
                        + f"; install: {install_cmd or 'by the build command'}; build: {build_cmd or 'none'}; "
                        f"start: {snapshot.get('start_command') or 'npm start'}")
                    if install_cmd and build_cmd:
                        build_log.step(f"The build command does not install dependencies, so Rover runs `{install_cmd}` first.")
                    if (env.get("NODE_ENV") or "").lower() == "production" and not install_cmd:
                        build_log.step("NODE_ENV=production is set for the build: your build command's install will skip "
                                       "devDependencies (TypeScript, bundlers). Remove it from build-time variables, or "
                                       "leave the install to Rover.", "warn")
                web = None
                if runtime == "python":
                    with SessionLocal() as db:
                        public_hosts = _hostnames(db, db.get(Service, svc_id))
                    web = python_web_plan(context, snapshot.get("build_command") or "", env, public_hosts)
                    if web.frontend_dir:
                        build_log.step(f"Front-end found in {web.frontend_dir}/package.json: Rover builds it first with "
                                       f"`{web.frontend_install} && {web.frontend_build}` (Node.js), then the Python app")
                    if web.post_build:
                        build_log.step(f"Django collects static files after the build: `{web.post_build}`")
                    for warning in web.warnings:
                        build_log.step(warning, "warn")
                    generated = provide_secret_keys(svc_id, web.missing_env, env, [build_log, deploy_log])
                    if generated:
                        build_log.step(_generated_warning(generated), "warn")
                    missing = [n for n in web.missing_env if n not in generated]
                    if missing:
                        # Stop before a build of several minutes whose container would crash at start anyway.
                        names = ", ".join(missing)
                        raise RuntimeError(
                            f"Django settings need {names}, which {'is' if len(missing) == 1 else 'are'} "
                            f"not set. Add {'it' if len(missing) == 1 else 'them'} under Environment "
                            "and deploy again.")
                    snapshot["django"] = web.django
                spec = BuildSpec(runtime=runtime, build_command=snapshot.get("build_command") or "",
                                 start_command=snapshot.get("start_command") or "",
                                 publish_directory=snapshot.get("publish_directory") or "",
                                 language_version=detected.language_version if detected and detected.runtime == runtime else None,
                                 port=port, package_manager=pinned_package_manager(pm_repo),
                                 cache_key=org_id, install_command=install_cmd, app_dir=app_dir,
                                 next_cache_key=(f"{svc_id}-{app_dir}".replace("/", "-")
                                                 if detected and detected.framework == "next" else ""),
                                 install_files=install_files,
                                 frontend_dir=web.frontend_dir if web else "",
                                 frontend_install=web.frontend_install if web else "",
                                 frontend_build=web.frontend_build if web else "",
                                 post_build_command=web.post_build if web else "")
                snapshot["app_dir"] = app_dir
                dockerfile = os.path.join(workdir, "Dockerfile.rover")
                Path(dockerfile).write_text(render_dockerfile(spec), encoding="utf-8")
                if SPA_SERVER_PATH in (snapshot.get("start_command") or ""):
                    # Front-end builds (React/Vite, ...) run as a Node.js web service on Rover's own server.
                    os.makedirs(os.path.join(context, ".rover"), exist_ok=True)
                    Path(context, SPA_SERVER_PATH).write_text(SPA_SERVER_SOURCE, encoding="utf-8")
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
            key_env = build_env_for_key(env, runtime, detected.framework if detected and detected.runtime == runtime
                                        else None, Path(dockerfile).read_text(encoding="utf-8", errors="replace"))
            key = build_key(s.secret_key, sha, Path(dockerfile).read_bytes(), env_file_for_build(key_env).encode(),
                            os.path.relpath(build_context, checkout_dir))
            reused = eng.find_image(image_repository(slug), BUILD_KEY_LABEL, key)
            if reused and eng.tag_image(reused, image_ref):
                build_log.step(f"Nothing to rebuild: commit {sha[:12]}, build settings and build variables are "
                               f"unchanged, so Rover reuses image {reused}")
                with SessionLocal() as db:
                    db.get(Deployment, deployment_id).image_ref = image_ref
                    db.commit()
            else:
                remaining = s.build_timeout_seconds
                if build_line and build_line.limit not in (-1, None) and build_line.used is not None:
                    remaining = max(60, min(remaining, int((build_line.limit - build_line.used) * 60)))
                if not _BUILD_SLOTS.acquire(blocking=False):
                    build_log.step(f"Waiting for a free build slot (MAX_CONCURRENT_BUILDS={s.max_concurrent_builds})")
                    while not _BUILD_SLOTS.acquire(timeout=5):
                        if should_cancel():
                            raise DeployCancelled()
                tail: deque[str] = deque(maxlen=80)

                def build_line_sink(line: str) -> None:
                    tail.append(line)
                    build_log(line)

                try:
                    build_started = time.monotonic()
                    eng.build_image(build_context, dockerfile, image_ref, on_line=build_line_sink, build_env_file=env_file,
                                    timeout=remaining, should_cancel=should_cancel, labels={BUILD_KEY_LABEL: key})
                except RuntimeError:
                    if runtime == "node":
                        hint = explain_command_not_found("\n".join(tail), installed=bool(install_cmd) or bool(
                            re.search(r"(npm\s+(ci|i|install)|pnpm\s+(i|install)|yarn|bun\s+(i|install))", snapshot.get("build_command") or "")),
                            pkg=_read_json(context, "package.json"),
                            workspace_pkgs=(_read_json(build_context, "package.json"),) if build_context != context else ())
                        if hint:
                            build_log.step(hint, "error")
                    raise
                finally:
                    _BUILD_SLOTS.release()
                build_log.flush()
                with SessionLocal() as db:
                    record_usage(db, org_id, "build_seconds", int(time.monotonic() - build_started),
                                 service_id=svc_id, deployment_id=deployment_id)
                    d = db.get(Deployment, deployment_id)
                    d.image_ref = image_ref
                    db.commit()
                build_started = None
                build_log.step("Build finished")

        if should_cancel():
            raise DeployCancelled()
        _move(deployment_id, sm.DEPLOYING, "Starting container")
        port = int(snapshot.get("port") or 10000)
        host_cpu_m = host_cpu_millicores()
        if host_cpu_m and cpu_m > host_cpu_m:
            # Docker refuses --cpus above the host's CPU count, which would fail every deploy.
            deploy_log.step(f"The plan allows {cpu_m / 1000:g} vCPU per instance but this worker has "
                            f"{host_cpu_m // 1000}; using {host_cpu_m // 1000}", "warn")
            cpu_m = host_cpu_m
        profile = HardeningProfile(limits=ResourceLimits(memory_mb=ram_mb, cpu_millicores=cpu_m),
                                   network=network, oci_runtime=s.oci_runtime or None)
        if snapshot.get("runtime") == "static":
            # Legacy only: a rollback to an image built before static hosting was removed (nginx needs these).
            profile.tmpfs_paths = ("/tmp", "/var/cache/nginx", "/var/run")
        elif (snapshot.get("detection") or {}).get("framework") == "next" and SPA_SERVER_PATH not in (snapshot.get("start_command") or ""):
            # next start writes its image-optimization and ISR cache here; the root filesystem is read-only.
            app_dir = (snapshot.get("app_dir") or "").strip("/")  # monorepo member: the app runs in /app/<app_dir>
            profile.tmpfs_paths = ("/tmp", f"/app/{app_dir}/.next/cache" if app_dir else "/app/.next/cache")
        eng.ensure_network(network, _attachments())
        eng.remove_container(new_container)
        with SessionLocal() as db:
            public_hosts = _hostnames(db, db.get(Service, svc_id))
        # Like RENDER_EXTERNAL_HOSTNAME: lets an app allow its own address (Django ALLOWED_HOSTS, CSRF origins).
        run_env = {"ROVER_EXTERNAL_HOSTNAME": public_hosts[0],
                   "ROVER_EXTERNAL_URL": f"{s.deployment_url_scheme}://{public_hosts[0]}",
                   **env, "PORT": str(port), "ROVER_SERVICE": slug, "ROVER_DEPLOYMENT_ID": deployment_id}
        deploy_log.step(f"Starting container (memory {ram_mb} MB, cpu {cpu_m / 1000:.2f})")
        eng.run_container(name=new_container, image_ref=image_ref, env=run_env, service_slug=slug,
                          profile=profile, labels={"rover.deployment": deployment_id}, on_line=deploy_log)
        with SessionLocal() as db:
            d = db.get(Deployment, deployment_id)
            d.container_id = new_container
            db.commit()

        health_path = snapshot.get("health_check_path") or "/"
        deadline = time.monotonic() + s.health_check_timeout_seconds
        deploy_log.step(f"Waiting for the app to respond on port {port} at {health_path}")
        healthy, detail, pause = False, "", 0.25
        restarted = False
        while time.monotonic() < deadline:
            if should_cancel():
                raise DeployCancelled()
            state = eng.inspect_state(new_container)
            if state is None or state.get("Status") in ("exited", "dead"):
                crash_lines: list[str] = []

                def _keep(line: str) -> None:
                    crash_lines.append(line)
                    deploy_log(line)

                eng.logs_since(new_container, None, _keep)
                reason = crash_reason(crash_lines)
                # The app stopped because a signing key such as SECRET_KEY is missing (settings the pre-build
                # check could not read): make one up, as before the build, and start the same image once more.
                generated = [] if restarted else provide_secret_keys(
                    svc_id, _SECRET_NAME_IN_TEXT_RE.findall("\n".join(crash_lines[-60:])), env,
                    [build_log, deploy_log])
                if generated:
                    restarted = True
                    deploy_log.step(_generated_warning(generated), "warn")
                    run_env.update({n: env[n] for n in generated})
                    eng.remove_container(new_container)
                    deploy_log.step("Starting the container again with the generated value")
                    eng.run_container(name=new_container, image_ref=image_ref, env=run_env, service_slug=slug,
                                      profile=profile, labels={"rover.deployment": deployment_id}, on_line=deploy_log)
                    deadline = time.monotonic() + s.health_check_timeout_seconds
                    pause = 0.25
                    continue
                raise RuntimeError(f"Container exited (code {state.get('ExitCode') if state else '?'}) during startup"
                                   + (f": {reason}" if reason else ""))
            healthy, detail = http_health(new_container, port, health_path)
            if healthy:
                break
            # Most apps answer within a second or two: check often at first, then back off to 1 s.
            time.sleep(pause)
            pause = min(1.0, pause * 2)
        if not healthy:
            eng.logs_since(new_container, None, deploy_log)
            raise RuntimeError(f"Health check failed after {s.health_check_timeout_seconds}s ({detail}). "
                               f"Make sure the app listens on 0.0.0.0:$PORT ({port}).")
        deploy_log.step(f"Health check passed ({detail})")
        if snapshot.get("django"):
            # Django answers 400 to a Host header missing from ALLOWED_HOSTS: check the real address before
            # switching traffic, so a misconfigured release never replaces a working one.
            _ok, public = http_health(new_container, port, health_path, host_header=public_hosts[0])
            if public == "HTTP 400":
                eng.logs_since(new_container, None, deploy_log)
                raise RuntimeError(
                    f"Django answers 400 Bad Request for {public_hosts[0]}: the host is not in ALLOWED_HOSTS. Add "
                    f"it (e.g. ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', '').split(',') with ALLOWED_HOSTS="
                    f"{','.join(public_hosts)} under Environment, or use ROVER_EXTERNAL_HOSTNAME) and redeploy.")

        with SessionLocal() as db:
            svc = db.get(Service, svc_id)
            # Deploys of one service can run side by side (a push lands while the previous commit builds).
            # Whichever finishes last must not win: only a deploy newer than the live one may take traffic.
            serving = db.get(Deployment, svc.current_deployment_id) if svc.current_deployment_id else None
            if serving is not None and serving.id != deployment_id and                     serving.created_at > db.get(Deployment, deployment_id).created_at:
                raise NewerDeploymentLive(serving.id)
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
            # Let Traefik load the new route (file provider, ~1 s) before the old app stops, then stop it with
            # SIGTERM so requests it is serving can finish; only then remove it.
            time.sleep(s.route_switch_grace_seconds)
            eng.stop_container(old_container)
            eng.remove_container(old_container)
            deploy_log.step(f"Retired previous container {old_container}")
        prune_images(eng, slug, keep={image_ref})
        url = ensure_tunnel(slug, svc_id, deploy_log)
        if url:
            deploy_log.step(f"Public URL (temporary Cloudflare Quick Tunnel; changes if the tunnel restarts): {url}")
        deploy_log.step("Your service is live")
        _set_job(job_id, status="succeeded", finished_at=utcnow())
        _finish_notify(deployment_id, "live")
        return "live"

    except (DeployCancelled, CommandCancelled):
        eng.remove_container(new_container)
        _fail(deployment_id, svc_id, sm.CANCELLED, "Cancelled by user", job_id)
        return "cancelled"
    except NewerDeploymentLive as exc:
        eng.remove_container(new_container)
        message = f"Not switched: newer deployment {str(exc)[:8]} went live while this one was building"
        deploy_log.step(message, "warn")

        def superseded() -> None:
            with SessionLocal() as db:
                dep = db.get(Deployment, deployment_id)
                if dep and dep.status in sm.IN_PROGRESS:
                    sm.transition(db, dep, sm.SUPERSEDED, message)
                    db.commit()
        with_db_retry(superseded)
        _set_job(job_id, status="succeeded", finished_at=utcnow())
        return "superseded"
    except (CommandTimeout, BuildSpecError, Exception) as exc:  # noqa: BLE001 - report every failure
        log.exception("deployment %s failed", deployment_id)
        eng.remove_container(new_container)
        _fail(deployment_id, svc_id, sm.FAILED, str(exc)[:1000] or type(exc).__name__, job_id)
        return "failed"
    finally:
        if build_started is not None:
            seconds = int(time.monotonic() - build_started)

            def usage() -> None:
                with SessionLocal() as db:
                    record_usage(db, org_id, "build_seconds", seconds, service_id=svc_id, deployment_id=deployment_id)
                    db.commit()
            try:
                with_db_retry(usage)
            except Exception:  # noqa: BLE001 - usage accounting must not change the deploy outcome
                log.exception("could not record build usage for %s", deployment_id)
        build_log.flush()
        deploy_log.flush()
        if workdir:
            shutil.rmtree(workdir, ignore_errors=True)
        deployment_alert(deployment_id)  # after the flush, so the email sees every warning


def _fail(deployment_id: str, svc_id: str, target: str, message: str, job_id: str | None) -> None:
    def write() -> None:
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
    with_db_retry(write)  # must land: otherwise the service shows "Deploying" forever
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


# ---- per-service public URLs via Cloudflare Quick Tunnels --------------------------------
# No domain is needed: each live service gets its own temporary https://<random>.trycloudflare.com
# URL. The tunnel container joins only that service's network and forwards to the gateway with the
# service's Host header, so routing still goes through Traefik. URLs change when a tunnel restarts.
# Tunnel hostnames are hyphenated words; this never matches api.trycloudflare.com from error messages.
TUNNEL_URL_RE = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com")


def tunnel_name(slug: str) -> str:
    return f"rover-tunnel-{slug}"


def _store_tunnel(service_id: str, url: str | None) -> None:
    from app.security.crypto import new_token

    with SessionLocal() as db:
        svc = db.get(Service, service_id)
        if svc is None:
            return
        rows = db.scalars(select(Domain).where(Domain.service_id == service_id, Domain.kind == "tunnel")).all()
        host = url.removeprefix("https://") if url else None
        for d in rows:
            if d.hostname != host:
                db.delete(d)
        if host and not any(d.hostname == host for d in rows):
            db.add(Domain(service_id=service_id, organization_id=svc.organization_id, hostname=host, kind="tunnel",
                          verification_token=new_token(16), verified_at=utcnow(), certificate_status="issued"))
        db.commit()


def ensure_tunnel(slug: str, service_id: str, log=None) -> str | None:
    """Start (or reuse) the service's Quick Tunnel and record its current URL. Returns the URL or None."""
    s = get_settings()
    say = getattr(log, "step", log) or (lambda *_a: None)  # tunnel status lines are platform steps
    if not s.service_tunnels:
        return None
    if not s.traefik_container:
        say("Public tunnel skipped: TRAEFIK_CONTAINER is not set", "warn")
        return None
    name = tunnel_name(slug)
    state = RUNNER.run(["docker", "inspect", "-f", "{{.State.Running}}", name], capture=True, timeout=15)
    if state.returncode != 0 or state.output.strip() != "true":
        RUNNER.run(["docker", "rm", "-f", name], capture=True, timeout=30)
        started = RUNNER.run([
            "docker", "run", "-d", "--name", name, "--network", network_name(slug), "--restart", "unless-stopped",
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges:true", "--memory=96m", "--cpus=0.25",
            "--pids-limit=64", "--label", f"rover.tunnel={slug}", s.cloudflared_image,
            "tunnel", "--no-autoupdate", "--url", f"http://{s.traefik_container}:80",
            "--http-host-header", f"{slug}.{s.deployment_base_domain}",
        ], capture=True, timeout=300)
        if started.returncode != 0:
            say(f"Public tunnel could not start: {started.output.strip()[-300:]}", "warn")
            return None
    for _ in range(45):
        found = TUNNEL_URL_RE.findall(RUNNER.run(["docker", "logs", name], capture=True, timeout=15).output or "")
        if found:
            url = found[-1]  # after a tunnel restart the newest URL is the valid one
            _store_tunnel(service_id, url)
            return url
        time.sleep(1)
    say("The public tunnel started but Cloudflare has not assigned a URL yet; it will appear on the service page.", "warn")
    return None


def remove_tunnel(slug: str, service_id: str) -> None:
    RUNNER.run(["docker", "rm", "-f", tunnel_name(slug)], capture=True, timeout=30)
    _store_tunnel(service_id, None)


def refresh_tunnels() -> None:
    """Re-read tunnel URLs for live services in this region (they change after a reboot or tunnel restart).
    With SERVICE_TUNNELS off (a real domain serves <slug>.<base>), leftover per-service Quick Tunnels
    from earlier runs are removed: their containers and their "tunnel" domain rows."""
    if not get_settings().service_tunnels:
        with SessionLocal() as db:
            stale = db.execute(select(Service.slug, Service.id).join(Domain, Domain.service_id == Service.id).where(
                Domain.kind == "tunnel", Service.region == get_settings().region).distinct()).all()
        for slug, sid in stale:
            try:
                remove_tunnel(slug, sid)
                log.info("removed leftover quick tunnel for %s", slug)
            except Exception:  # noqa: BLE001
                log.exception("could not remove leftover tunnel for %s", slug)
        return
    with SessionLocal() as db:
        live = [(svc.slug, svc.id) for svc in db.scalars(select(Service).where(
            Service.status == "live", Service.deleted_at.is_(None), Service.region == get_settings().region))]
    for slug, sid in live:
        try:
            ensure_tunnel(slug, sid)
        except Exception:  # noqa: BLE001 - one broken tunnel must not stop the others
            log.exception("tunnel refresh failed for %s", slug)


# ---- lifecycle -------------------------------------------------------------------------
def _current_container(db, svc: Service) -> str | None:
    dep = db.get(Deployment, svc.current_deployment_id) if svc.current_deployment_id else None
    return dep.container_id if dep else None


def runtime_manager() -> DockerRuntimeAdapter:
    """The runtime plane (see rover_engine.runtime). Docker today; the contract is substrate neutral."""
    return DockerRuntimeAdapter(engine())


def lifecycle(kind: str, service_id: str, job_id: str | None = None) -> str:
    eng = engine()
    rt = DockerRuntimeAdapter(eng)
    with SessionLocal() as db:
        svc = db.get(Service, service_id)
        if svc is None:
            return "missing"
        name = _current_container(db, svc)
        sink = LogSink(svc.id, svc.current_deployment_id, "deploy")
        ok, failure = True, ""
        # Every status recorded below is what Docker reported after the action, never assumed.
        if kind == "stop_service" and name:
            try:
                st = rt.stop_runtime(name)
                write_route(svc.slug, [], None)
                remove_tunnel(svc.slug, svc.id)
                svc.status = "stopped"
                sink.step(f"Service stopped (Docker reports {st.status.value})")
            except RuntimeOperationError as exc:
                ok = False
                failure = f"Stop failed: {exc}"
                sink.step(failure, "error")
        elif kind == "start_service" and name:
            try:
                rt.start_runtime(name)
                write_route(svc.slug, _hostnames(db, svc), f"http://{name}:{_port(db, svc)}")
                svc.status, svc.container_started_at = "live", utcnow()
                db.commit()
                ensure_tunnel(svc.slug, svc.id, sink)
                sink.step("Service started (running, verified with Docker)")
            except RuntimeOperationError as exc:
                ok = False
                if exc.state is not None and exc.state.status.value == "crashed":
                    svc.status = "failed"
                failure = f"Service failed to start: {exc}"
                sink.step(failure, "error")
        elif kind == "restart_service" and name:
            try:
                rt.restart_runtime(name)
                svc.container_started_at = utcnow()
                sink.step("Service restarted (running, verified with Docker)")
            except RuntimeOperationError as exc:
                ok = False
                if exc.state is not None and exc.state.status.value == "crashed":
                    svc.status = "failed"
                    write_route(svc.slug, [], None)
                failure = f"Restart failed: {exc}"
                sink.step(failure, "error")
        elif kind == "delete_service":
            if name:
                try:
                    rt.delete_runtime(name)
                except RuntimeOperationError as exc:
                    sink.step(f"Container removal not confirmed: {exc}", "warn")
            write_route(svc.slug.split("-deleted-")[0], [], None)
            remove_tunnel(svc.slug.split("-deleted-")[0], svc.id)
            eng.remove_network(network_name(svc.slug.split("-deleted-")[0]), _attachments())
            prune_images(eng, svc.slug.split("-deleted-")[0], keep=set(), retain=0)
        db.commit()
        sink.flush()
    if not ok:
        service_alert(service_id, kind.replace("_service", ""), failure)
    _set_job(job_id, status="succeeded" if ok else "failed", finished_at=utcnow())
    return "ok" if ok else "failed"


def _port(db, svc: Service) -> int:
    dep = db.get(Deployment, svc.current_deployment_id)
    return int((dep.config_snapshot or {}).get("port") or 10000)


# ---- project suspend / resume (one service per job; see app/services/project_lifecycle.py) -----------
def project_service_operation(item_id: str, job_id: str | None = None) -> str:
    """Stop (suspend) or start (resume) one service's existing container for a project operation and
    record the verified outcome on the item. Never removes containers, images, volumes or records."""
    from app.models import ProjectOperationItem
    from app.services import project_lifecycle

    eng = engine()
    with SessionLocal() as db:
        item = db.get(ProjectOperationItem, item_id)
        if item is None or item.status != "pending":
            return "skipped"  # duplicate delivery or already expired
        op_id = item.operation_id
        svc = db.get(Service, item.service_id)
        sink = LogSink(svc.id, svc.current_deployment_id, "deploy")
        try:
            if item.action == "stop":
                ok, detail = _suspend_service(db, eng, svc, sink)
                if ok:
                    svc.status_before_suspend, svc.status = item.prior_status, "suspended"
            else:
                ok, detail = _resume_service(db, eng, svc, item.prior_status, sink)
        except Exception as exc:  # docker timeout, engine error, ...
            log.exception("project %s of service %s failed", item.action, svc.id)
            ok, detail = False, f"{type(exc).__name__}: {str(exc)[:300]}"
        item.status, item.detail = ("done" if ok else "failed"), detail
        db.commit()
        sink.flush()
        project_lifecycle.finalize(db, op_id)
    return "ok" if ok else "failed"


def _suspend_service(db, eng: DockerEngine, svc: Service, sink: LogSink) -> tuple[bool, str]:
    name = _current_container(db, svc)
    state = eng.inspect_state(name) if name else None
    if state is not None and state.get("Running"):
        sink.step("Project suspended: stopping the container (nothing is deleted)")
        eng.stop_container(name)
        state = eng.inspect_state(name)
        if state is not None and state.get("Running"):
            return False, "The container is still running after docker stop"
    write_route(svc.slug, [], None)  # unknown host -> Traefik 404, never another service
    remove_tunnel(svc.slug, svc.id)
    if state is None:
        sink.step("Project suspended (no container was running)")
        return True, "No container was running"
    sink.step("Service suspended; container stopped")
    return True, f"Container {name} stopped"


def _resume_service(db, eng: DockerEngine, svc: Service, prior: str, sink: LogSink) -> tuple[bool, str]:
    name = _current_container(db, svc)
    state = eng.inspect_state(name) if name else None
    if state is None:
        # The container is gone (removed by hand, Docker reset). Release the service so it can be deployed.
        svc.status, svc.status_before_suspend = "failed", None
        sink.step("Resume failed: the container no longer exists. Deploy the service again.", "error")
        return False, "The container no longer exists; deploy this service again"
    if not state.get("Running"):
        sink.step("Project resumed: starting the container")
        if not eng.start_container(name):
            return False, "docker start failed; the service stays suspended"
    port = _port(db, svc)
    dep = db.get(Deployment, svc.current_deployment_id)
    path = (dep.config_snapshot or {}).get("health_check_path") or "/"
    timeout = get_settings().health_check_timeout_seconds
    sink.step(f"Waiting for the app to respond on port {port} at {path}")
    deadline, healthy, detail = time.monotonic() + timeout, False, ""
    while time.monotonic() < deadline:
        st = eng.inspect_state(name)
        if st is None or st.get("Status") in ("exited", "dead"):
            detail = f"container exited (code {st.get('ExitCode') if st else '?'})"
            break
        healthy, detail = http_health(name, port, path)
        if healthy:
            break
        time.sleep(2)
    if not healthy:
        if prior == "failed":  # it was failing before the suspension too: restore exactly that
            svc.status, svc.status_before_suspend = "failed", None
            sink.step(f"Service started but its health check still fails ({detail}), as before the suspension",
                      "warn")
            return True, f"Started; health check still failing as before the suspension ({detail})"
        eng.stop_container(name)  # back to a clean suspended state so a retry starts fresh
        sink.step(f"Health check did not pass ({detail}); the service stays suspended", "error")
        return False, f"Health check did not pass within {timeout}s ({detail}); the service stays suspended"
    write_route(svc.slug, _hostnames(db, svc), f"http://{name}:{port}")
    svc.status, svc.status_before_suspend, svc.container_started_at = "live", None, utcnow()
    db.commit()
    ensure_tunnel(svc.slug, svc.id, sink)
    sink.step(f"Service resumed; health check passed ({detail})")
    return True, f"Running; health check passed ({detail})"


def sync_routes(service_id: str) -> None:
    with SessionLocal() as db:
        svc = db.get(Service, service_id)
        if svc is None or svc.status != "live":
            return
        name = _current_container(db, svc)
        if name:
            if svc.region == get_settings().region:
                # A recreated Traefik (compose up, Docker restart) has lost the per-service network it was
                # attached to at deploy time; without this the route exists but every request is a 502.
                engine().ensure_network(network_name(svc.slug), _attachments())
            write_route(svc.slug, _hostnames(db, svc), f"http://{name}:{_port(db, svc)}")


def reattach_gateway() -> int:
    """Re-attach Traefik and the worker to the network of every live service on this host (idempotent).
    Run by the reconcile cron so a Traefik recreated while the worker kept running is repaired too."""
    with SessionLocal() as db:
        slugs = list(db.scalars(select(Service.slug).where(
            Service.status == "live", Service.deleted_at.is_(None), Service.region == get_settings().region)))
    eng, done = engine(), 0
    for slug in slugs:
        try:
            eng.ensure_network(network_name(slug), _attachments())
            done += 1
        except Exception as exc:  # one broken network must not block the others
            log.warning("gateway re-attach failed for %s: %s", slug, exc)
    return done


def sync_generated_domains() -> int:
    """Keep each service's generated "Rover URL" row at <slug>.<DEPLOYMENT_BASE_DOMAIN> with the
    current HTTPS mode, e.g. after moving from localhost to riteshkr.xyz. A name already used by
    another row is left alone (never steals a hostname). Returns how many rows changed."""
    s = get_settings()
    base = s.deployment_base_domain.lower()
    status = generated_cert_status()
    changed = 0
    with SessionLocal() as db:
        rows = db.execute(select(Domain, Service.slug).join(Service, Service.id == Domain.service_id).where(
            Domain.kind == "generated", Domain.deleted_at.is_(None), Service.deleted_at.is_(None))).all()
        for d, slug in rows:
            want = f"{slug}.{base}"
            if d.hostname != want and not db.scalar(select(Domain.id).where(Domain.hostname == want)):
                d.hostname = want
                changed += 1
            if d.hostname == want and d.certificate_status != status:
                d.certificate_status = status
                changed += 1
        db.commit()
    return changed


PLATFORM_REDIRECTS_FILE = "_platform-redirects.yml"  # service slugs never start with "_"


def write_platform_redirects() -> int:
    """Traefik redirects for platform hostnames (PLATFORM_REDIRECTS), e.g. www.<domain> -> the dashboard.
    Without one, a visitor typing www gets Traefik's bare 404. Removed when the setting is empty."""
    s = get_settings()
    redirects = {}
    for item in s.platform_redirects.split(","):
        host, sep, target = item.strip().partition("=")
        if sep and host.strip() and target.strip():
            redirects[host.strip().lower()] = target.strip()
    routes = Path(s.traefik_routes_dir)
    routes.mkdir(parents=True, exist_ok=True)
    target = routes / PLATFORM_REDIRECTS_FILE
    if not redirects:
        target.unlink(missing_ok=True)
        return 0
    tmp = routes / f".{PLATFORM_REDIRECTS_FILE}.tmp"
    tmp.write_text(redirect_config(redirects), encoding="utf-8")
    os.replace(tmp, target)
    return len(redirects)


def sync_all_routes() -> None:
    """Rewrite the Traefik route of every live service (worker start-up), e.g. after the platform
    domain or edge TLS mode changed. Only containers this worker knows about are routed."""
    try:
        write_platform_redirects()
    except Exception as exc:
        log.warning("platform redirects not written: %s", exc)
    try:
        n = sync_generated_domains()
        if n:
            log.info("updated %d generated domain(s) to %s", n, get_settings().deployment_base_domain)
    except Exception as exc:
        log.warning("generated domain sync failed: %s", exc)
    with SessionLocal() as db:
        ids = list(db.scalars(select(Service.id).where(Service.status == "live", Service.deleted_at.is_(None))))
    for sid in ids:
        try:
            sync_routes(sid)
        except Exception as exc:  # one bad service must not block the others
            log.warning("route sync failed for %s: %s", sid, exc)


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
        slugs = [(s.id, s.organization_id, s.slug) for s in services]
    for svc_id, org_id, dep_id in targets:
        try:
            _sweep_one(eng, svc_id, org_id, dep_id)
        except Exception:
            log.exception("runtime sweep failed for %s", svc_id)
    try:
        meter_bandwidth(slugs)
    except Exception:
        log.exception("bandwidth metering failed")


# Traefik counts the bytes of every request and response per route service (svc-<slug>@file).
_DOCKER_TS_RE = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s?")
_CRASH_LINE_RE = re.compile(r"^(?:[\w.]+\.)?(\w*(?:Error|Exception|Exit|ImproperlyConfigured))\b:?\s*(.*)$")


def crash_reason(lines: list[str]) -> str:
    """The last 'SomeError: message' line of a crashed app's output, for the failure summary.

    Like `django.core.exceptions.ImproperlyConfigured: SECRET_KEY ... must be set.` becomes
    `ImproperlyConfigured: SECRET_KEY ... must be set.`. Empty when nothing looks like an error.
    """
    for raw in reversed(lines):
        line = _DOCKER_TS_RE.sub("", raw).strip()
        m = _CRASH_LINE_RE.match(line)
        if m and m.group(2):
            return f"{m.group(1)}: {m.group(2)}"[:240]
    return ""


_TRAEFIK_BYTES_RE = re.compile(
    r'^traefik_service_(?:requests|responses)_bytes_total\{[^}]*\bservice="svc-([a-z0-9-]+)@file"[^}]*\}\s+(\S+)\s*$',
    re.M)
# Last counter value seen per service slug. The first reading after a worker start is only a baseline.
_BANDWIDTH_SEEN: dict[str, int] = {}


def traefik_service_bytes() -> dict[str, int] | None:
    """Total request + response bytes Traefik has proxied per service slug since it started, or None
    when the metrics cannot be read (no Traefik container, or it is down)."""
    s = get_settings()
    if not s.traefik_container or not s.meter_bandwidth:
        return None
    r = RUNNER.run(["docker", "exec", s.traefik_container, "wget", "-qO-", "http://127.0.0.1:8082/metrics"],
                   capture=True, timeout=15)
    if r.returncode != 0:
        return None
    totals: dict[str, int] = {}
    for slug, value in _TRAEFIK_BYTES_RE.findall(r.output or ""):
        try:
            totals[slug] = totals.get(slug, 0) + int(float(value))
        except ValueError:
            continue
    return totals


def meter_bandwidth(services: list[tuple[str, str, str]]) -> None:
    """Record the bytes each service served since the last sweep as bandwidth usage.
    ``services`` holds (service id, organization id, slug)."""
    totals = traefik_service_bytes()
    if totals is None:
        return
    with SessionLocal() as db:
        for svc_id, org_id, slug in services:
            now = totals.get(slug)
            if now is None:
                continue
            prev = _BANDWIDTH_SEEN.get(slug)
            _BANDWIDTH_SEEN[slug] = now
            if prev is None:
                continue
            # A smaller value means Traefik restarted and its counters began again from zero.
            record_usage(db, org_id, "bandwidth_bytes", now - prev if now >= prev else now, service_id=svc_id)
        db.commit()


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
        secrets = _env_for(db, svc_id)[1]  # mask secret env values the app prints, like build/deploy logs
    state = eng.inspect_state(name)
    running = bool(state and state.get("Running"))
    stats = eng.stats(name) if running else None
    healthy = http_health(name, port, health_path)[0] if running else False

    sink = LogSink(svc_id, dep_id, "runtime", secrets)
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


# Longest a deployment may legitimately sit in one in-progress state without a status change.
STALE_GRACE_SECONDS = 15 * 60


def fail_stale_deployments() -> int:
    """Crash recovery. Jobs run at most once (max_tries=1), so a worker that died or restarted mid-job leaves
    its deployment "building" forever. A deployment of this region that has not changed state for longer
    than any job can run is orphaned: mark it failed (with the reason) so the service is usable again."""
    s = get_settings()
    cutoff = utcnow() - timedelta(seconds=s.build_timeout_seconds + s.health_check_timeout_seconds + STALE_GRACE_SECONDS)
    with SessionLocal() as db:
        rows = db.execute(select(Deployment.id, Deployment.service_id).where(
            Deployment.status.in_((sm.PREPARING, sm.BUILDING, sm.DEPLOYING)),
            Deployment.region == s.region, Deployment.updated_at < cutoff)).all()
    for dep_id, svc_id in rows:
        log.warning("deployment %s is stale (no progress since before %s); marking failed", dep_id, cutoff.isoformat())
        _fail(dep_id, svc_id, sm.FAILED, "The build worker stopped while this deployment was in progress "
              "(no progress for too long). Nothing is running from it; redeploy to try again.", None)
    close_orphaned_jobs()
    return len(rows)


def close_orphaned_jobs() -> int:
    """Close job records left "enqueued"/"running" that can never finish: their deployment already ended
    (failed, cancelled, superseded or live) or their service was deleted. Without this they stay counted as
    waiting/running work on the Infrastructure page forever. Only jobs of this region's services, and only
    after the same grace a deployment gets, so a job that is merely slow is never touched."""
    s = get_settings()
    cutoff = utcnow() - timedelta(seconds=s.build_timeout_seconds + s.health_check_timeout_seconds + STALE_GRACE_SECONDS)
    closed = 0
    with SessionLocal() as db:
        rows = db.execute(
            select(WorkerJob, Deployment.status, Service.deleted_at)
            .join(Service, Service.id == WorkerJob.service_id)
            .outerjoin(Deployment, Deployment.id == WorkerJob.deployment_id)
            .where(WorkerJob.status.in_(("enqueued", "running")), WorkerJob.enqueued_at < cutoff,
                   Service.region == s.region)).all()
        for job, dep_status, deleted_at in rows:
            if dep_status == sm.LIVE:
                job.status, job.error = "succeeded", None
            elif dep_status in sm.TERMINAL:
                job.status, job.error = ("cancelled" if dep_status == sm.CANCELLED else "failed"), f"Deployment {dep_status}"
            elif deleted_at is not None:
                job.status, job.error = "cancelled", "Service deleted"
            else:
                continue
            job.finished_at = utcnow()
            closed += 1
        db.commit()
    if closed:
        log.info("closed %d job record(s) whose deployment ended or whose service was deleted", closed)
    return closed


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
            slug = svc.slug.split("-deleted-")[0]
            write_route(slug, [], None)
            eng.remove_network(network_name(slug), _attachments())
            prune_images(eng, slug, keep=set(), retain=0)


def image_repository(slug: str) -> str:
    return f"{get_settings().image_prefix}/{slug}"


def prune_images(eng: DockerEngine, slug: str, keep: set[str], retain: int | None = None) -> list[str]:
    """Keep the newest ``IMAGE_RETENTION`` images of a service (plus ``keep``) and remove the rest, so a
    laptop or worker disk does not fill up with one image per deploy. Never raises: cleanup must not
    change a deploy's outcome. Images still used by a container are refused by Docker and stay."""
    retain = get_settings().image_retention if retain is None else retain
    removed: list[str] = []
    try:
        tags = eng.list_images(image_repository(slug))
        for ref in tags[retain:]:
            if ref not in keep and eng.remove_image(ref):
                removed.append(ref)
    except Exception:  # noqa: BLE001
        log.exception("image cleanup failed for %s", slug)
    if removed:
        log.info("removed %d old image(s) of %s", len(removed), slug)
    return removed


def prune_build_cache() -> None:
    try:
        engine().prune_build_cache()
    except Exception:  # noqa: BLE001
        log.exception("build cache prune failed")
    # Free registry layers no service's newest build uses. Only while no build runs: a garbage collection
    # during a push could delete layers that push has just uploaded.
    held = 0
    try:
        while held < get_settings().max_concurrent_builds and _BUILD_SLOTS.acquire(blocking=False):
            held += 1
        if held == get_settings().max_concurrent_builds:
            engine().registry_gc()
    except Exception:  # noqa: BLE001
        log.exception("build registry cleanup failed")
    finally:
        for _ in range(held):
            _BUILD_SLOTS.release()


CREDENTIAL_GRACE = timedelta(days=7)


def prune_expired_credentials() -> dict[str, int]:
    """Sessions and email tokens that expired, were revoked or were used more than a week ago can never be
    accepted again; without this they pile up forever (one row per sign-in). Always on."""
    from sqlalchemy import delete, or_

    from app.models import EmailToken, UserSession

    cutoff = utcnow() - CREDENTIAL_GRACE
    removed = {"user_sessions": 0, "email_tokens": 0}
    try:
        with SessionLocal() as db:
            removed["user_sessions"] = db.execute(delete(UserSession).where(or_(
                UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff))).rowcount or 0
            removed["email_tokens"] = db.execute(delete(EmailToken).where(or_(
                EmailToken.expires_at < cutoff, EmailToken.used_at < cutoff))).rowcount or 0
            db.commit()
    except Exception:  # noqa: BLE001 - housekeeping must not stop the rest; logged with the cause
        log.exception("expired session cleanup failed")
    return removed


def prune_assistant_conversations() -> int:
    """Assistant conversations with no message for ASSISTANT_RETENTION_DAYS (0 = keep forever) are deleted."""
    from sqlalchemy import delete

    from app.models import AssistantConversation, AssistantMessage

    days = get_settings().assistant_retention_days
    if not days:
        return 0
    try:
        with SessionLocal() as db:
            old = select(AssistantConversation.id).where(AssistantConversation.updated_at < utcnow() - timedelta(days=days))
            db.execute(delete(AssistantMessage).where(AssistantMessage.conversation_id.in_(old)))
            removed = db.execute(delete(AssistantConversation).where(
                AssistantConversation.updated_at < utcnow() - timedelta(days=days))).rowcount or 0
            db.commit()
            return removed
    except Exception:  # noqa: BLE001 - logged with the cause; the rest of housekeeping continues
        log.exception("assistant retention cleanup failed")
        return 0


def prune_old_rows() -> dict[str, int]:
    """Delete log lines and metric samples older than LOG_RETENTION_DAYS / METRICS_RETENTION_DAYS (0 = keep).
    Per service, so each DELETE uses the (service_id, ...) indexes instead of scanning the whole table."""
    from sqlalchemy import delete

    s = get_settings()
    removed = {"log_lines": 0, "service_metrics": 0, **prune_expired_credentials()}
    if not (s.log_retention_days or s.metrics_retention_days):
        return removed
    with SessionLocal() as db:
        service_ids = list(db.scalars(select(Service.id).where(Service.region == s.region)))
    for sid in service_ids:
        try:
            with SessionLocal() as db:
                if s.log_retention_days:
                    cutoff = utcnow() - timedelta(days=s.log_retention_days)
                    removed["log_lines"] += db.execute(delete(LogLine).where(
                        LogLine.service_id == sid, LogLine.ts < cutoff)).rowcount or 0
                if s.metrics_retention_days:
                    cutoff = utcnow() - timedelta(days=s.metrics_retention_days)
                    removed["service_metrics"] += db.execute(delete(ServiceMetric).where(
                        ServiceMetric.service_id == sid, ServiceMetric.ts < cutoff)).rowcount or 0
                db.commit()
        except Exception:  # noqa: BLE001 - one service must not stop the others
            log.exception("retention cleanup failed for %s", sid)
    if any(removed.values()):
        log.info("retention cleanup removed %s", removed)
    return removed
