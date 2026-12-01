"""Creating deployments and lifecycle jobs (control plane side)."""
from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Deployment, DeploymentEvent, LogLine, Service, WorkerJob
from app.services import state_machine as sm
from app.services.audit import audit
from app.services.quotas import QuotaExceeded, check_can_run
from app.services.regions import require_deployable
from app.workers.queue import QueueUnavailable, enqueue


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "service"


# Subdomains of DEPLOYMENT_BASE_DOMAIN that belong to the platform itself; a service can never take one.
RESERVED_SLUGS = frozenset({
    "rover", "app", "api", "www", "admin", "dashboard", "console", "status", "docs", "blog", "mail", "smtp",
    "ftp", "ns1", "ns2", "cdn", "static", "assets", "auth", "login", "traefik", "grafana", "metrics", "edge",
})


def unique_service_slug(db: Session, name: str) -> str:
    base = slugify(name)
    slug, n = base, 1
    while slug in RESERVED_SLUGS or db.scalar(select(Service.id).where(Service.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    return slug


def config_snapshot(svc: Service) -> dict:
    cfg, repo = svc.configuration, svc.repository
    return {
        "runtime": cfg.runtime, "root_directory": cfg.root_directory, "build_command": cfg.build_command,
        "start_command": cfg.start_command, "publish_directory": cfg.publish_directory,
        "dockerfile_path": cfg.dockerfile_path, "port": cfg.port, "health_check_path": cfg.health_check_path,
        "overridden_fields": list(cfg.overridden_fields or []), "detection": cfg.detection,
        "repo": None if repo is None else {"provider": repo.provider, "clone_url": repo.clone_url,
                                           "repo_full_name": repo.repo_full_name,
                                           "installation_id": repo.installation_id},
    }


# Shared with the UI so a hand-off failure is never mistaken for a build failure.
HANDOFF_FAILED_PREFIX = "The build did not start."


def _dispatch(db: Session, dep: Deployment, kind: str, payload: dict) -> None:
    job = WorkerJob(kind=kind, deployment_id=dep.id, service_id=dep.service_id, payload=payload)
    db.add(job)
    db.commit()
    try:
        enqueue(kind, region=dep.region, job_id=job.id, deployment_id=dep.id)
    except QueueUnavailable as exc:
        # Hand-off failure: no worker ever received the job, so nothing was built. Say exactly that,
        # in the deployment record, its event timeline and its deploy log (so the Logs tab is not empty).
        db.refresh(dep)
        message = (f"{HANDOFF_FAILED_PREFIX} Rover could not submit the deployment to its build worker: {exc}. "
                   "Check that Redis is running and REDIS_URL points at it, then redeploy.")
        if dep.status == sm.QUEUED:
            sm.transition(db, dep, sm.FAILED, message)
            db.add(LogLine(service_id=dep.service_id, deployment_id=dep.id, stream="deploy", level="error",
                           message=f"==> {message}"))
        job.status, job.error = "failed", str(exc)
        svc = db.get(Service, dep.service_id)
        if svc and svc.status == "deploying":
            svc.status = "failed"
        db.commit()


def require_trusted(repo_full_name: str) -> None:
    """Private beta: only repositories on TRUSTED_REPOS may be built (customer code runs on the operator's machine)."""
    if not get_settings().repo_trusted(repo_full_name):
        raise HTTPException(403, f"{repo_full_name} is not on this Rover installation's trusted repository list "
                                 "(TRUSTED_REPOS). Ask the operator to add it.")


def create_deployment(db: Session, svc: Service, *, trigger: str, actor_id: str | None,
                      commit_sha: str | None = None, commit_message: str | None = None,
                      rollback_of: Deployment | None = None) -> Deployment:
    from app.services.project_lifecycle import require_active

    require_active(svc.project)  # suspended (or mid suspend/resume) projects never start builds
    if svc.status == "suspended":
        raise HTTPException(409, "Service is suspended")
    if svc.repository is None:
        raise HTTPException(409, "Service has no source repository")
    require_trusted(svc.repository.repo_full_name)
    require_deployable(db, svc.region)  # never falls back to another region
    try:
        check_can_run(db, svc.organization_id)
    except QuotaExceeded as exc:
        raise HTTPException(402, str(exc)) from exc

    # Older queued deployments of this service will never run once a newer one exists.
    for old in db.scalars(select(Deployment).where(Deployment.service_id == svc.id,
                                                   Deployment.status == sm.QUEUED)):
        sm.transition(db, old, sm.SUPERSEDED, "A newer deployment was queued")

    snapshot = rollback_of.config_snapshot if rollback_of else config_snapshot(svc)
    dep = Deployment(
        service_id=svc.id, organization_id=svc.organization_id, created_by_id=actor_id, trigger=trigger,
        branch=rollback_of.branch if rollback_of else svc.repository.branch,
        commit_sha=rollback_of.commit_sha if rollback_of else commit_sha,
        commit_message=rollback_of.commit_message if rollback_of else commit_message,
        rollback_of_id=rollback_of.id if rollback_of else None,
        image_ref=rollback_of.image_ref if rollback_of else None,
        build_status="skipped" if rollback_of else "pending",
        region=svc.region,
        config_snapshot=snapshot,
    )
    db.add(dep)
    db.flush()
    message = (f"Rollback to deployment {rollback_of.id[:8]}" if rollback_of
               else f"Triggered by {trigger.replace('_', ' ')}")
    db.add(DeploymentEvent(deployment_id=dep.id, from_status=None, to_status=sm.QUEUED, message=message))
    svc.status = "deploying"
    audit(db, f"deployment.{trigger}", org_id=svc.organization_id, actor_id=actor_id,
          target_type="deployment", target_id=dep.id, service_id=svc.id)
    _dispatch(db, dep, "build_and_deploy", {"rollback": bool(rollback_of)})
    return dep


def cancel_deployment(db: Session, dep: Deployment, actor_id: str) -> Deployment:
    if dep.status not in sm.IN_PROGRESS:
        raise HTTPException(409, f"Deployment is already {dep.status}")
    if dep.status == sm.QUEUED:
        sm.transition(db, dep, sm.CANCELLED, "Cancelled before the build started")
        svc = db.get(Service, dep.service_id)
        if svc and svc.status == "deploying":
            svc.status = "live" if svc.current_deployment_id else "created"
    else:
        # The worker checks this flag between steps and stops the running build.
        dep.cancel_requested = True
    audit(db, "deployment.cancel", org_id=dep.organization_id, actor_id=actor_id, target_type="deployment",
          target_id=dep.id)
    db.commit()
    return dep


def lifecycle_job(db: Session, svc: Service, kind: str, actor_id: str) -> None:
    """stop_service | start_service | restart_service, executed by the runtime plane."""
    job = WorkerJob(kind=kind, service_id=svc.id, payload={})
    db.add(job)
    audit(db, f"service.{kind.removesuffix('_service')}", org_id=svc.organization_id, actor_id=actor_id,
          target_type="service", target_id=svc.id)
    db.commit()
    try:
        enqueue(kind, region=svc.region, job_id=job.id, service_id=svc.id)
    except QueueUnavailable as exc:
        job.status, job.error = "failed", str(exc)
        db.commit()
        raise HTTPException(503, str(exc)) from exc
