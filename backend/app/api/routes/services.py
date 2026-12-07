from __future__ import annotations

import asyncio
import re
import time
from datetime import timedelta

from fastapi.encoders import jsonable_encoder
from fastapi import APIRouter, Depends, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_project, get_service, membership, verified_user
from app.core.config import get_settings
from app.core.db import SessionLocal, get_db
from app.models import (
    Deployment, DeploymentEvent, Domain, EnvironmentVariable, GitHubInstallation, LogLine, RepositoryConnection,
    AuditLog, Service, ServiceConfiguration, ServiceMetric, User,
)
from app.models.base import utcnow
from app.schemas.resources import (ApplySuggestionIn, DeployIn, EnvVarIn, EnvVarOut, ServiceConfigIn, ServiceCreate,
                                   ServicePatch)
from app.security.crypto import decrypt, encrypt, new_token
from app.security.sessions import SESSION_COOKIE, lookup_session_user
from app.services import deploys
from app.services import project_lifecycle, repo_access
from app.services import regions as regions_svc
from app.services.edge import generated_cert_status
from app.services.audit import audit
from app.services.quotas import QuotaExceeded, check_can_create
from app.services.serializers import deployment_dict, service_dict
from app.services.state_machine import IN_PROGRESS, LIVE, SUPERSEDED
from rover_engine.security.urls import UnsafeURLError, validate_git_url

router = APIRouter(prefix="/api", tags=["services"])

OVERRIDABLE = ("runtime", "root_directory", "build_command", "start_command", "publish_directory", "port")
_DEFAULTS = {k: ServiceConfigIn.model_fields[k].default for k in OVERRIDABLE}


def _default_overrides(values: dict) -> list[str]:
    """Without an explicit list, any field that differs from its default counts as user-set."""
    return [k for k in OVERRIDABLE if k in values and values[k] is not None and values[k] != _DEFAULTS[k]]

# Tests disable DNS resolution of git hosts.
RESOLVE_GIT_HOSTS = True


def _resolve_source(db: Session, org_id: str, body: ServiceCreate) -> RepositoryConnection:
    src = body.source
    if src.type == "public_git":
        if not src.repo_url:
            raise HTTPException(422, "repo_url is required for public Git sources")
        try:
            clone_url, full_name = validate_git_url(src.repo_url, get_settings().allowed_git_host_list,
                                                    resolve=RESOLVE_GIT_HOSTS)
        except UnsafeURLError as exc:
            raise HTTPException(422, str(exc)) from exc
        return RepositoryConnection(provider="public_git", repo_full_name=full_name, clone_url=clone_url,
                                    branch=src.branch)
    if not get_settings().github_configured:
        raise HTTPException(409, "The GitHub App is not configured on this Rover installation")
    inst = db.get(GitHubInstallation, src.installation_id or "")
    if inst is None or inst.organization_id != org_id or inst.suspended_at is not None:
        raise HTTPException(404, "GitHub installation not found")
    if not src.repo_full_name or not re.fullmatch(r"[\w.\-]+/[\w.\-]+", src.repo_full_name) or ".." in src.repo_full_name:
        raise HTTPException(422, "repo_full_name must be owner/repo")
    return RepositoryConnection(provider="github_app", installation_id=inst.id, repo_full_name=src.repo_full_name,
                                clone_url=f"https://github.com/{src.repo_full_name}.git", branch=src.branch)


@router.get("/orgs/{org_id}/services")
def list_services(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    rows = db.scalars(select(Service).where(Service.organization_id == org_id, Service.deleted_at.is_(None))
                      .order_by(Service.updated_at.desc())).all()
    return [service_dict(s) for s in rows]


@router.post("/services", status_code=201)
def create_service(body: ServiceCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = get_project(db, user, body.project_id)
    project_lifecycle.require_active(project)
    org_id = project.organization_id
    if body.deploy_now and user.email_verified_at is None:
        raise HTTPException(403, "Verify your email address before deploying")
    # Region must exist and be enabled; deploying right away also needs a live worker there.
    region = (regions_svc.require_deployable if body.deploy_now else regions_svc.get_enabled)(db, body.region)
    try:
        check_can_create(db, org_id, "services")
    except QuotaExceeded as exc:
        raise HTTPException(402, str(exc)) from exc
    repo = _resolve_source(db, org_id, body)
    repo_access.verify_source(db, org_id, repo)  # GitHub repos: live check through this org's own installation
    svc = Service(organization_id=org_id, project_id=project.id, name=body.name.strip(),
                  slug=deploys.unique_service_slug(db, body.name), kind=body.kind, region=region.id,
                  instance_type=body.instance_type, auto_deploy=body.auto_deploy)
    svc.configuration = ServiceConfiguration(
        runtime=body.runtime if body.runtime != "auto" else "auto", root_directory=body.root_directory,
        build_command=body.build_command, start_command=body.start_command,
        publish_directory=body.publish_directory, dockerfile_path=body.dockerfile_path or "Dockerfile",
        port=body.port, health_check_path=body.health_check_path,
        overridden_fields=sorted(set(body.overridden_fields)) if body.overridden_fields is not None
        else _default_overrides(body.model_dump()))
    svc.repository = repo
    db.add(svc)
    db.flush()
    seen = set()
    for ev in body.env_vars:
        if ev.key in seen:
            raise HTTPException(422, f"Duplicate environment variable {ev.key}")
        seen.add(ev.key)
        db.add(EnvironmentVariable(service_id=svc.id, key=ev.key, value_encrypted=encrypt(ev.value),
                                   is_secret=ev.is_secret))
    s = get_settings()
    db.add(Domain(service_id=svc.id, organization_id=org_id, hostname=f"{svc.slug}.{s.deployment_base_domain}",
                  kind="generated", verification_token=new_token(16), verified_at=utcnow(),
                  certificate_status=generated_cert_status()))
    audit(db, "service.created", org_id=org_id, actor_id=user.id, target_type="service", target_id=svc.id)
    db.commit()
    dep = None
    if body.deploy_now:
        dep = deploys.create_deployment(db, svc, trigger="manual", actor_id=user.id, commit_sha=body.commit_sha)
    db.refresh(svc)
    return {**service_dict(svc), "deployment": deployment_dict(dep) if dep else None}


@router.get("/services/{service_id}")
def get_service_detail(service_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return service_dict(get_service(db, user, service_id))


@router.patch("/services/{service_id}")
def update_service(service_id: str, body: ServicePatch, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        svc.name = data.pop("name").strip()
    if "auto_deploy" in data:
        svc.auto_deploy = bool(data.pop("auto_deploy"))
    if "branch" in data:
        svc.repository.branch = data.pop("branch")
    explicit = data.pop("overridden_fields", None)
    cfg = svc.configuration
    for key, value in data.items():
        if value is not None:
            setattr(cfg, key, value)
    if explicit is not None:
        cfg.overridden_fields = sorted(set(explicit))
    else:
        touched = [k for k in OVERRIDABLE if data.get(k) is not None]
        cfg.overridden_fields = sorted(set(cfg.overridden_fields or []) | set(touched))
    audit(db, "service.updated", org_id=svc.organization_id, actor_id=user.id, target_type="service",
          target_id=svc.id, fields=sorted(body.model_dump(exclude_unset=True)))
    db.commit()
    db.refresh(svc)
    return service_dict(svc)


@router.post("/services/{service_id}/config/apply-suggestion")
def apply_suggestion(service_id: str, body: ApplySuggestionIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """Replace the chosen fields with the latest detected values and stop treating them as overrides."""
    svc = get_service(db, user, service_id)
    cfg = svc.configuration
    det = cfg.detection or {}
    if not det:
        raise HTTPException(409, "No detection is available yet. Deploy once or inspect the repository first.")
    for name in sorted(body.fields, key=lambda n: n != "runtime"):  # runtime first
        if name == "root_directory":
            continue  # detection runs inside the root; it never suggests a different one here
        if name in ("build_command", "start_command", "publish_directory") and det.get("runtime") != cfg.runtime:
            raise HTTPException(409, f"The suggestion is for {det.get('runtime')}, but the service uses {cfg.runtime}")
        if name == "runtime" and not det.get("supported", True):
            raise HTTPException(409, f"Rover cannot build {det.get('runtime')} natively")
        setattr(cfg, name, det.get(name) if name != "port" else int(det.get("port") or cfg.port))
    cfg.overridden_fields = sorted(set(cfg.overridden_fields or []) - set(body.fields))
    audit(db, "service.config_suggestion_applied", org_id=svc.organization_id, actor_id=user.id,
          target_type="service", target_id=svc.id, fields=sorted(body.fields))
    db.commit()
    db.refresh(svc)
    return service_dict(svc)


@router.delete("/services/{service_id}", status_code=204)
def delete_service(service_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id, "admin")
    if svc.project.lifecycle_status in project_lifecycle.BUSY:
        raise HTTPException(409, "This service's project is being suspended or resumed. Wait for it to finish.")
    for dep in db.scalars(select(Deployment).where(Deployment.service_id == svc.id,
                                                   Deployment.status.in_(IN_PROGRESS))):
        dep.cancel_requested = True
    if svc.current_deployment_id:
        try:
            deploys.lifecycle_job(db, svc, "delete_service", user.id)
        except HTTPException:
            pass  # queue down: the worker's reconciliation removes containers of deleted services
    svc.deleted_at = utcnow()
    svc.status = "deleted"
    # Free the slug and hostnames for reuse; history stays attached by id.
    svc.slug = f"{svc.slug[:40]}-deleted-{svc.id[:8]}"
    for d in db.scalars(select(Domain).where(Domain.service_id == svc.id, Domain.deleted_at.is_(None))):
        d.deleted_at = utcnow()
        d.hostname = f"deleted-{d.id}.{d.hostname}"[:253]
    audit(db, "service.deleted", org_id=svc.organization_id, actor_id=user.id, target_type="service",
          target_id=svc.id)
    db.commit()
    return Response(status_code=204)


# ---- deployment actions --------------------------------------------------------------
@router.post("/services/{service_id}/deploys", status_code=201)
def deploy(service_id: str, body: DeployIn, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    dep = deploys.create_deployment(db, svc, trigger="manual", actor_id=user.id, commit_sha=body.commit_sha)
    return deployment_dict(dep, svc.name)


@router.get("/services/{service_id}/deploys")
def list_service_deploys(service_id: str, limit: int = Query(50, le=200), user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    rows = db.scalars(select(Deployment).where(Deployment.service_id == svc.id)
                      .order_by(Deployment.created_at.desc()).limit(limit)).all()
    return [deployment_dict(d, svc.name) for d in rows]


@router.get("/orgs/{org_id}/deploys")
def list_org_deploys(org_id: str, status: str | None = None, limit: int = Query(50, le=200),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    # Deleted services' deploys stay stored (audit, usage) but are not listed.
    q = select(Deployment, Service.name).join(Service, Service.id == Deployment.service_id).where(
        Deployment.organization_id == org_id, Service.deleted_at.is_(None))
    if status:
        q = q.where(Deployment.status == status)
    rows = db.execute(q.order_by(Deployment.created_at.desc()).limit(limit)).all()
    return [deployment_dict(d, name) for d, name in rows]


def _get_deployment(db: Session, user: User, deployment_id: str) -> tuple[Deployment, Service]:
    dep = db.get(Deployment, deployment_id)
    if dep is None:
        raise HTTPException(404, "Deployment not found")
    svc = get_service(db, user, dep.service_id)
    return dep, svc


@router.get("/deploys/{deployment_id}")
def get_deploy(deployment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    dep, svc = _get_deployment(db, user, deployment_id)
    events = db.scalars(select(DeploymentEvent).where(DeploymentEvent.deployment_id == dep.id)
                        .order_by(DeploymentEvent.created_at)).all()
    return {**deployment_dict(dep, svc.name), "events": [
        {"id": e.id, "from_status": e.from_status, "to_status": e.to_status, "message": e.message,
         "created_at": e.created_at} for e in events]}


@router.post("/deploys/{deployment_id}/cancel")
def cancel(deployment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    dep, svc = _get_deployment(db, user, deployment_id)
    return deployment_dict(deploys.cancel_deployment(db, dep, user.id), svc.name)


@router.post("/deploys/{deployment_id}/redeploy", status_code=201)
def redeploy(deployment_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    dep, svc = _get_deployment(db, user, deployment_id)
    new = deploys.create_deployment(db, svc, trigger="redeploy", actor_id=user.id, commit_sha=dep.commit_sha,
                                    commit_message=dep.commit_message)
    return deployment_dict(new, svc.name)


@router.post("/deploys/{deployment_id}/rollback", status_code=201)
def rollback(deployment_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    dep, svc = _get_deployment(db, user, deployment_id)
    if dep.status not in (LIVE, SUPERSEDED) or not dep.image_ref:
        raise HTTPException(409, "Only previously successful deployments with a built image can be restored")
    if dep.id == svc.current_deployment_id:
        raise HTTPException(409, "This deployment is already live")
    new = deploys.create_deployment(db, svc, trigger="rollback", actor_id=user.id, rollback_of=dep)
    return deployment_dict(new, svc.name)


def _service_action(service_id: str, action: str, user: User, db: Session) -> dict:
    svc = get_service(db, user, service_id)
    project_lifecycle.require_active(svc.project)
    if not svc.current_deployment_id:
        raise HTTPException(409, "Service has no successful deployment yet")
    if action in ("restart", "stop") and svc.status not in ("live", "failed"):
        raise HTTPException(409, f"Service is {svc.status}")
    if action == "start" and svc.status != "stopped":
        raise HTTPException(409, "Service is not stopped")
    audit(db, f"service.{action}_requested", org_id=svc.organization_id, actor_id=user.id, target_type="service",
          target_id=svc.id)
    deploys.lifecycle_job(db, svc, f"{action}_service", user.id)
    return {"status": "accepted"}


@router.post("/services/{service_id}/restart", status_code=202)
def restart_service(service_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    return _service_action(service_id, "restart", user, db)


@router.post("/services/{service_id}/stop", status_code=202)
def stop_service(service_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    return _service_action(service_id, "stop", user, db)


@router.post("/services/{service_id}/start", status_code=202)
def start_service(service_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    return _service_action(service_id, "start", user, db)


# ---- environment variables -----------------------------------------------------------
def _env_out(ev: EnvironmentVariable) -> EnvVarOut:
    return EnvVarOut(id=ev.id, key=ev.key, is_secret=ev.is_secret,
                     value=None if ev.is_secret else decrypt(ev.value_encrypted), updated_at=ev.updated_at)


@router.get("/services/{service_id}/env", response_model=list[EnvVarOut])
def list_env(service_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    rows = db.scalars(select(EnvironmentVariable).where(EnvironmentVariable.service_id == svc.id)
                      .order_by(EnvironmentVariable.key)).all()
    return [_env_out(r) for r in rows]


@router.put("/services/{service_id}/env", response_model=EnvVarOut)
def upsert_env(service_id: str, body: EnvVarIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    ev = db.scalar(select(EnvironmentVariable).where(EnvironmentVariable.service_id == svc.id,
                                                     EnvironmentVariable.key == body.key))
    if ev is None:
        ev = EnvironmentVariable(service_id=svc.id, key=body.key, value_encrypted="")
        db.add(ev)
    ev.value_encrypted = encrypt(body.value)
    ev.is_secret = body.is_secret
    audit(db, "env.set", org_id=svc.organization_id, actor_id=user.id, target_type="service", target_id=svc.id,
          key=body.key)
    db.commit()
    return _env_out(ev)


@router.delete("/services/{service_id}/env/{key}", status_code=204)
def delete_env(service_id: str, key: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    ev = db.scalar(select(EnvironmentVariable).where(EnvironmentVariable.service_id == svc.id,
                                                     EnvironmentVariable.key == key))
    if ev is None:
        raise HTTPException(404, "Variable not found")
    db.delete(ev)
    audit(db, "env.deleted", org_id=svc.organization_id, actor_id=user.id, target_type="service",
          target_id=svc.id, key=key)
    db.commit()
    return Response(status_code=204)


# ---- logs, events, metrics -----------------------------------------------------------
def _log_query(service_id: str, stream: str, deployment_id: str | None, after_id: int, q: str | None,
               level: str | None):
    query = select(LogLine).where(LogLine.service_id == service_id, LogLine.stream == stream, LogLine.id > after_id)
    if deployment_id:
        query = query.where(LogLine.deployment_id == deployment_id)
    if q:
        query = query.where(LogLine.message.ilike(f"%{q[:200]}%"))
    if level:
        query = query.where(LogLine.level == level)
    return query


def _line(r: LogLine) -> dict:
    return {"id": r.id, "ts": r.ts, "level": r.level, "stream": r.stream, "message": r.message,
            "deployment_id": r.deployment_id}


STREAMS = ("build", "deploy", "runtime")


@router.get("/services/{service_id}/logs")
def get_logs(service_id: str, stream: str = Query("runtime"), deployment_id: str | None = None,
             after_id: int = 0, q: str | None = None, level: str | None = None, limit: int = Query(500, le=2000),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    if stream not in STREAMS:
        raise HTTPException(422, "Unknown log stream")
    svc = get_service(db, user, service_id)
    query = _log_query(svc.id, stream, deployment_id, after_id, q, level)
    if after_id == 0:  # initial load: most recent `limit` lines, oldest first
        rows = list(reversed(db.scalars(query.order_by(LogLine.id.desc()).limit(limit)).all()))
    else:
        rows = db.scalars(query.order_by(LogLine.id).limit(limit)).all()
    return [_line(r) for r in rows]


@router.get("/services/{service_id}/logs/download", response_class=PlainTextResponse)
def download_logs(service_id: str, stream: str = Query("runtime"), deployment_id: str | None = None,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    if stream not in STREAMS:
        raise HTTPException(422, "Unknown log stream")
    svc = get_service(db, user, service_id)
    rows = db.scalars(_log_query(svc.id, stream, deployment_id, 0, None, None).order_by(LogLine.id).limit(50_000))
    body = "\n".join(f"{r.ts.isoformat()} [{r.level.upper()}] {r.message}" for r in rows)
    name = f"{svc.slug}-{stream}{'-' + deployment_id[:8] if deployment_id else ''}.log"
    return PlainTextResponse(body + "\n", headers={"Content-Disposition": f'attachment; filename="{name}"'})


WS_REAUTH_SECONDS = 15


def _poll_lines(service_id: str, stream: str, deployment_id: str | None, after: int) -> list[dict]:
    with SessionLocal() as db:
        rows = db.scalars(_log_query(service_id, stream, deployment_id, after, None, None)
                          .order_by(LogLine.id).limit(500)).all()
        # Same encoding as the REST log endpoint (datetimes as ISO 8601); send_json can't serialise datetime.
        return jsonable_encoder([_line(r) for r in rows])


@router.websocket("/services/{service_id}/logs/ws")
async def logs_ws(websocket: WebSocket, service_id: str, stream: str = "runtime",
                  deployment_id: str | None = None, after_id: int = 0):
    # Cookies ride along on WebSocket upgrades, so block cross-site pages from opening one.
    origin = websocket.headers.get("origin")
    if origin and origin not in get_settings().cors_origin_list:
        await websocket.close(code=4403)
        return
    if stream not in STREAMS:
        await websocket.close(code=4422)
        return
    token = websocket.cookies.get(SESSION_COOKIE)

    def authorized() -> bool:
        """Session still valid (not revoked, expired or of a deleted user) and still a member of the org."""
        with SessionLocal() as db:
            user = lookup_session_user(db, token)
            if user is None:
                return False
            try:
                get_service(db, user, service_id)
            except HTTPException:
                return False
            return True

    # Turso round trips take ~200 ms: never run them on the event loop, or every open log tab stalls the API.
    if not await run_in_threadpool(authorized):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    last = after_id
    checked = time.monotonic()
    try:
        while True:
            if time.monotonic() - checked >= WS_REAUTH_SECONDS:
                # Logging out, losing org membership or deleting the service ends an open stream too.
                if not await run_in_threadpool(authorized):
                    await websocket.close(code=4401)
                    return
                checked = time.monotonic()
            payload = await run_in_threadpool(_poll_lines, service_id, stream, deployment_id, last)
            if payload:
                last = payload[-1]["id"]
                await websocket.send_json({"type": "lines", "lines": payload}, mode="text")
            await asyncio.sleep(1.0)
    except (WebSocketDisconnect, RuntimeError):
        return


@router.get("/services/{service_id}/events")
def service_events(service_id: str, limit: int = Query(100, le=500), user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    rows = db.execute(select(DeploymentEvent, Deployment.commit_sha).join(Deployment).where(
        Deployment.service_id == svc.id).order_by(DeploymentEvent.created_at.desc()).limit(limit)).all()
    return [{"id": e.id, "deployment_id": e.deployment_id, "commit_sha": sha, "from_status": e.from_status,
             "to_status": e.to_status, "message": e.message, "created_at": e.created_at} for e, sha in rows]


# Human wording for audited actions shown in a service's activity feed.
_ACTIVITY_TITLES = {
    "service.created": "Service created", "service.updated": "Settings changed",
    "service.config_suggestion_applied": "Build suggestion applied", "service.restart_requested": "Restart requested",
    "service.stop_requested": "Stop requested", "service.start_requested": "Start requested",
    "env.set": "Environment variable set", "env.deleted": "Environment variable deleted",
    "domain.added": "Domain added", "domain.verified": "Domain verified", "domain.removed": "Domain removed",
    "deployment.cancel": "Deploy cancelled",
}


@router.get("/services/{service_id}/activity")
def service_activity(service_id: str, limit: int = Query(100, ge=1, le=300), user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """One timeline for a service: deploy state changes plus audited actions (settings, env, domains, lifecycle).
    Everything comes from stored records; nothing is synthesised."""
    svc = get_service(db, user, service_id)
    items: list[dict] = []
    for e, sha in db.execute(select(DeploymentEvent, Deployment.commit_sha).join(Deployment).where(
            Deployment.service_id == svc.id).order_by(DeploymentEvent.created_at.desc()).limit(limit)).all():
        items.append({"id": f"ev-{e.id}", "kind": "deploy", "action": f"deploy.{e.to_status}", "status": e.to_status,
                      "title": e.message or e.to_status, "detail": None, "deployment_id": e.deployment_id,
                      "commit_sha": sha, "actor": None, "created_at": e.created_at})
    domain_ids = list(db.scalars(select(Domain.id).where(Domain.service_id == svc.id)))
    deploy_ids = list(db.scalars(select(Deployment.id).where(Deployment.service_id == svc.id)))
    targets = (AuditLog.target_type == "service") & (AuditLog.target_id == svc.id)
    if domain_ids:
        targets |= (AuditLog.target_type == "domain") & AuditLog.target_id.in_(domain_ids)
    if deploy_ids:
        targets |= (AuditLog.target_type == "deployment") & AuditLog.target_id.in_(deploy_ids)
    rows = db.execute(select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.actor_user_id)
                      .where(targets).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    for a, email in rows:
        d = a.details or {}
        detail = d.get("key") or d.get("hostname") or (", ".join(d["fields"]) if isinstance(d.get("fields"), list) else None)
        items.append({"id": f"au-{a.id}", "kind": a.action.split(".")[0], "action": a.action, "status": None,
                      "title": _ACTIVITY_TITLES.get(a.action, a.action), "detail": detail,
                      "deployment_id": a.target_id if a.target_type == "deployment" else None, "commit_sha": None,
                      "actor": email, "created_at": a.created_at})
    items.sort(key=lambda i: i["created_at"], reverse=True)
    return items[:limit]


@router.get("/services/{service_id}/metrics")
def service_metrics(service_id: str, hours: int = Query(1, ge=1, le=72), user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    rows = db.scalars(select(ServiceMetric).where(ServiceMetric.service_id == svc.id,
                                                  ServiceMetric.ts >= utcnow() - timedelta(hours=hours))
                      .order_by(ServiceMetric.ts)).all()
    latest = rows[-1] if rows else None
    return {
        "available": bool(rows),
        "reason": None if rows else (
            "No samples yet. Metrics are reported by the runtime agent while the service is running."),
        "uptime_since": svc.container_started_at if svc.status == "live" else None,
        "latest": None if latest is None else {
            "ts": latest.ts, "cpu_percent": latest.cpu_percent, "memory_bytes": latest.memory_bytes,
            "memory_limit_bytes": latest.memory_limit_bytes, "net_rx_bytes": latest.net_rx_bytes,
            "net_tx_bytes": latest.net_tx_bytes, "restart_count": latest.restart_count, "healthy": latest.healthy},
        "samples": [{"ts": r.ts, "cpu_percent": r.cpu_percent, "memory_bytes": r.memory_bytes,
                     "net_rx_bytes": r.net_rx_bytes, "net_tx_bytes": r.net_tx_bytes} for r in rows],
    }


@router.get("/orgs/{org_id}/search")
def search(org_id: str, q: str = Query(min_length=1, max_length=100), user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    membership(db, user, org_id)
    like = f"%{q}%"
    services = db.scalars(select(Service).where(Service.organization_id == org_id, Service.deleted_at.is_(None),
                                                or_(Service.name.ilike(like), Service.slug.ilike(like))).limit(10))
    deps = db.scalars(select(Deployment).where(Deployment.organization_id == org_id,
                                               or_(Deployment.id.ilike(f"{q}%"), Deployment.commit_sha.ilike(f"{q}%")))
                      .limit(5))
    return {"services": [{"id": s.id, "name": s.name, "status": s.status} for s in services],
            "deployments": [{"id": d.id, "service_id": d.service_id, "status": d.status,
                             "commit_sha": d.commit_sha} for d in deps]}


__all__ = ["router", "IN_PROGRESS"]
