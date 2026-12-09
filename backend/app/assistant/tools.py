"""Read-only tools the model may request. The backend validates every call and runs it as the signed-in user.

Every lookup goes through the same membership checks as the API (``membership`` / ``get_service``), so a tool can
only see organizations the user belongs to; another tenant's ID answers "not found". Tools never return
environment variable values, tokens or cookies, and their output is labelled untrusted (logs and repository
content can contain text that looks like instructions).
"""
from __future__ import annotations

import json
from collections.abc import Callable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_service, membership
from app.models import (Deployment, Domain, EnvironmentVariable, LogLine, Organization, OrganizationMember, Project,
                        Service, User)
from app.services.quotas import usage_report
from app.services.serializers import failure_stage, service_url

MAX_RESULT_CHARS = 9000
LOG_LINES = 80

_SERVICE_ARG = {"service": {"type": "string", "description": "Service ID, slug or exact name, from get_my_services"}}


def _tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties or {}, "required": required or []}}}


DEFINITIONS = [
    _tool("get_my_projects", "List the user's projects in all their workspaces."),
    _tool("get_my_services", "List the user's services with status, URL, runtime and latest deploy status."),
    _tool("get_deployment_status", "Recent deployments of a service: status, failure reason and stage, commit, times.",
          _SERVICE_ARG, ["service"]),
    _tool("get_build_logs", "Build and deploy log lines of a deployment (latest one if no ID is given).",
          {**_SERVICE_ARG, "deployment_id": {"type": "string", "description": "Optional deployment ID"}},
          ["service"]),
    _tool("get_runtime_logs", "Most recent runtime log lines of a service's running app.", _SERVICE_ARG, ["service"]),
    _tool("get_service_configuration", "Runtime, root directory, build/start commands, port, health-check path, "
          "repository and environment variable NAMES (values are never returned).", _SERVICE_ARG, ["service"]),
    _tool("get_domain_status", "Domains of a service with verification and certificate status.", _SERVICE_ARG,
          ["service"]),
    _tool("get_usage_summary", "Plan limits and usage this billing period for the user's workspaces."),
]
NAMES = {d["function"]["name"] for d in DEFINITIONS}


class ToolError(Exception):
    pass


def _org_ids(db: Session, user: User) -> list[str]:
    return list(db.scalars(select(OrganizationMember.organization_id).join(Organization).where(
        OrganizationMember.user_id == user.id, Organization.deleted_at.is_(None))))


def _resolve_service(db: Session, user: User, ref: str) -> Service:
    ref = (ref or "").strip()
    if not ref or len(ref) > 120:
        raise ToolError("Give a service ID, slug or name from get_my_services.")
    try:
        return get_service(db, user, ref)
    except HTTPException:
        pass
    matches = db.scalars(select(Service).where(
        Service.organization_id.in_(_org_ids(db, user)), Service.deleted_at.is_(None),
        (Service.slug == ref.lower()) | (Service.name == ref))).all()
    if len(matches) == 1:
        return get_service(db, user, matches[0].id)  # same membership check as the API
    if len(matches) > 1:
        raise ToolError(f"Several services are called {ref!r}; use the ID from get_my_services.")
    raise ToolError(f"No service {ref!r} in your workspaces.")


def _dep(d: Deployment) -> dict:
    return {"id": d.id, "status": d.status, "build_status": d.build_status, "failure_stage": failure_stage(d),
            "error": (d.error_message or "")[:1500] or None, "trigger": d.trigger, "branch": d.branch,
            "commit": (d.commit_sha or "")[:12] or None, "commit_message": d.commit_message,
            "created_at": d.created_at.isoformat(), "completed_at": d.completed_at.isoformat() if d.completed_at else None}


def _lines(db: Session, *conditions, limit: int = LOG_LINES) -> list[str]:
    rows = db.scalars(select(LogLine).where(*conditions).order_by(LogLine.id.desc()).limit(limit)).all()
    return [f"[{r.stream}/{r.level}] {r.message[:400]}" for r in reversed(rows)]


def get_my_projects(db: Session, user: User, **_) -> dict:
    orgs = _org_ids(db, user)
    projects = db.scalars(select(Project).where(Project.organization_id.in_(orgs), Project.deleted_at.is_(None))
                          .order_by(Project.created_at)).all()
    return {"projects": [{"id": p.id, "name": p.name, "status": p.lifecycle_status,
                          "services": len([s for s in p.services if s.deleted_at is None])} for p in projects]}


def get_my_services(db: Session, user: User, **_) -> dict:
    services = db.scalars(select(Service).where(Service.organization_id.in_(_org_ids(db, user)),
                                                Service.deleted_at.is_(None)).order_by(Service.created_at)).all()
    out = []
    for s in services:
        last = db.scalar(select(Deployment).where(Deployment.service_id == s.id)
                         .order_by(Deployment.created_at.desc()).limit(1))
        out.append({"id": s.id, "name": s.name, "slug": s.slug, "project": s.project.name, "status": s.status,
                    "url": service_url(s), "runtime": s.configuration.runtime if s.configuration else None,
                    "latest_deploy": last.status if last else None,
                    "latest_deploy_id": last.id if last else None,
                    "latest_deploy_at": last.created_at.isoformat() if last else None})
    return {"services": out}


def get_deployment_status(db: Session, user: User, service: str = "", **_) -> dict:
    svc = _resolve_service(db, user, service)
    deps = db.scalars(select(Deployment).where(Deployment.service_id == svc.id)
                      .order_by(Deployment.created_at.desc()).limit(5)).all()
    return {"service": svc.name, "service_status": svc.status, "url": service_url(svc),
            "live_deployment_id": svc.current_deployment_id, "deployments": [_dep(d) for d in deps]}


def get_build_logs(db: Session, user: User, service: str = "", deployment_id: str = "", **_) -> dict:
    svc = _resolve_service(db, user, service)
    q = select(Deployment).where(Deployment.service_id == svc.id)
    dep = db.scalar(q.where(Deployment.id == deployment_id)) if deployment_id else \
        db.scalar(q.order_by(Deployment.created_at.desc()).limit(1))
    if dep is None:
        raise ToolError("That service has no such deployment.")
    lines = _lines(db, LogLine.deployment_id == dep.id, LogLine.stream.in_(("build", "deploy")))
    return {"service": svc.name, "deployment": _dep(dep), "log_lines": lines}


def get_runtime_logs(db: Session, user: User, service: str = "", **_) -> dict:
    svc = _resolve_service(db, user, service)
    return {"service": svc.name, "service_status": svc.status,
            "log_lines": _lines(db, LogLine.service_id == svc.id, LogLine.stream == "runtime", limit=60)}


def get_service_configuration(db: Session, user: User, service: str = "", **_) -> dict:
    svc = _resolve_service(db, user, service)
    cfg, repo = svc.configuration, svc.repository
    names = db.scalars(select(EnvironmentVariable.key).where(EnvironmentVariable.service_id == svc.id)
                       .order_by(EnvironmentVariable.key)).all()
    return {"service": svc.name, "status": svc.status, "url": service_url(svc), "region": svc.region,
            "instance_type": svc.instance_type, "auto_deploy": svc.auto_deploy,
            "config": None if cfg is None else {
                "runtime": cfg.runtime, "root_directory": cfg.root_directory, "build_command": cfg.build_command,
                "start_command": cfg.start_command, "port": cfg.port, "health_check_path": cfg.health_check_path,
                "dockerfile_path": cfg.dockerfile_path, "overridden_fields": list(cfg.overridden_fields or [])},
            "repository": None if repo is None else {"repo": repo.repo_full_name, "branch": repo.branch},
            "environment_variable_names": list(names)}


def get_domain_status(db: Session, user: User, service: str = "", **_) -> dict:
    svc = _resolve_service(db, user, service)
    domains = db.scalars(select(Domain).where(Domain.service_id == svc.id)).all()
    return {"service": svc.name, "default_url": service_url(svc), "domains": [
        {"hostname": d.hostname, "kind": d.kind, "verified": d.verified_at is not None,
         "certificate_status": d.certificate_status,
         "last_checked_at": d.last_checked_at.isoformat() if d.last_checked_at else None} for d in domains]}


def get_usage_summary(db: Session, user: User, **_) -> dict:
    out = []
    for org_id in _org_ids(db, user):
        membership(db, user, org_id)
        acct, lines = usage_report(db, org_id)
        org = db.get(Organization, org_id)
        out.append({"workspace": org.name if org else org_id, "period_start": acct.current_period_start.isoformat(),
                    "limits": [{"name": ln.label, "unit": ln.unit, "limit": ln.limit, "used": ln.used,
                                "state": ln.state} for ln in lines]})
    return {"workspaces": out}


REGISTRY: dict[str, Callable[..., dict]] = {f.__name__: f for f in (
    get_my_projects, get_my_services, get_deployment_status, get_build_logs, get_runtime_logs,
    get_service_configuration, get_domain_status, get_usage_summary)}


def run(db: Session, user: User, name: str, raw_arguments: str) -> str:
    """Execute an approved tool and return a JSON string for the model. Unknown tools and bad arguments are
    reported back to the model as errors, never executed."""
    if name not in REGISTRY:
        return json.dumps({"error": f"Unknown tool {name!r}. Only these exist: {sorted(NAMES)}"})
    try:
        args = json.loads(raw_arguments or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except ValueError:
        return json.dumps({"error": "Arguments must be a JSON object."})
    args = {k: v for k, v in args.items() if k in ("service", "deployment_id") and isinstance(v, str)}
    try:
        result = REGISTRY[name](db, user, **args)
    except ToolError as exc:
        result = {"error": str(exc)}
    except HTTPException as exc:
        result = {"error": str(exc.detail)}
    text = json.dumps({"untrusted_data": result}, default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + '..."} (truncated)'
    return text
