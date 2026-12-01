"""Model -> API dict conversion. Secrets are never included."""
from __future__ import annotations

from app.core.config import get_settings
from app.models import Deployment, Domain, Service


def tunnel_url(svc: Service) -> str | None:
    """The service's temporary Cloudflare Quick Tunnel URL, if the worker has started one."""
    from sqlalchemy import select
    from sqlalchemy.orm import object_session

    from app.models import Domain

    db = object_session(svc)
    host = db.scalar(select(Domain.hostname).where(Domain.service_id == svc.id, Domain.kind == "tunnel",
                                                    Domain.deleted_at.is_(None))) if db else None
    return f"https://{host}" if host else None


def service_url(svc: Service) -> str:
    s = get_settings()
    # A temporary per-service Quick Tunnel URL is only used while SERVICE_TUNNELS is on; with a real
    # domain (compose.edge.yml) the service's URL is always <slug>.<DEPLOYMENT_BASE_DOMAIN>.
    tunnel = tunnel_url(svc) if s.service_tunnels else None
    return tunnel or f"{s.deployment_url_scheme}://{svc.slug}.{s.deployment_base_domain}"


def service_dict(svc: Service) -> dict:
    cfg = svc.configuration
    repo = svc.repository
    return {
        "id": svc.id, "organization_id": svc.organization_id, "project_id": svc.project_id,
        "name": svc.name, "slug": svc.slug, "kind": svc.kind, "status": svc.status, "region": svc.region,
        "instance_type": svc.instance_type, "auto_deploy": svc.auto_deploy,
        "current_deployment_id": svc.current_deployment_id, "url": service_url(svc),
        "url_is_temporary": tunnel_url(svc) is not None,
        "container_started_at": svc.container_started_at, "last_active_at": svc.last_active_at,
        "created_at": svc.created_at, "updated_at": svc.updated_at,
        "config": None if cfg is None else {
            "runtime": cfg.runtime, "root_directory": cfg.root_directory, "build_command": cfg.build_command,
            "start_command": cfg.start_command, "publish_directory": cfg.publish_directory,
            "dockerfile_path": cfg.dockerfile_path, "port": cfg.port, "health_check_path": cfg.health_check_path,
            "overridden_fields": list(cfg.overridden_fields or []), "detection": cfg.detection,
            "detected_commit_sha": cfg.detected_commit_sha, "detected_at": cfg.detected_at,
        },
        "repository": None if repo is None else {
            "provider": repo.provider, "repo_full_name": repo.repo_full_name, "branch": repo.branch,
            "url": repo.clone_url.removesuffix(".git"),
        },
    }


def failure_stage(d: Deployment) -> str | None:
    """Where a failed deployment stopped, derived from what the pipeline recorded:
    handoff (no worker ever started it), build (the build ran and failed), or deploy
    (build succeeded or was reused, but the container did not start or pass its health check)."""
    if d.status != "failed":
        return None
    if d.started_at is None:
        return "handoff"
    if d.build_status == "failed":
        return "build"
    if d.build_status in ("succeeded", "skipped") and d.image_ref:
        return "deploy"
    return "build" if d.build_status in ("running", "pending") else "prepare"


def deployment_dict(d: Deployment, service_name: str | None = None) -> dict:
    return {
        "id": d.id, "service_id": d.service_id, "service_name": service_name, "trigger": d.trigger,
        "status": d.status, "build_status": d.build_status, "branch": d.branch, "commit_sha": d.commit_sha,
        "commit_message": d.commit_message, "image_ref": d.image_ref, "error_message": d.error_message,
        "rollback_of_id": d.rollback_of_id, "region": d.region, "cancel_requested": d.cancel_requested,
        "created_at": d.created_at, "started_at": d.started_at, "completed_at": d.completed_at,
        # True once a worker picked the job up; False means the build never started.
        "build_started": d.started_at is not None,
        "failure_stage": failure_stage(d),
    }


def domain_dict(d: Domain) -> dict:
    s = get_settings()
    instructions = None
    if d.kind == "custom":
        instructions = {
            "txt_record": {"name": f"_rover-challenge.{d.hostname}", "value": d.verification_token},
            "cname_record": {"name": d.hostname, "value": s.custom_domain_target or None},
        }
    return {
        "id": d.id, "service_id": d.service_id, "hostname": d.hostname, "kind": d.kind,
        "verified": d.verified_at is not None, "verified_at": d.verified_at, "last_checked_at": d.last_checked_at,
        "certificate_status": d.certificate_status, "dns_instructions": instructions, "created_at": d.created_at,
    }
