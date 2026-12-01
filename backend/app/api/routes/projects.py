from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_project, membership
from app.core.db import get_db
from app.models import AuditLog, Deployment, Organization, Project, Service, User
from app.models.base import utcnow
from app.schemas.resources import ProjectIn, ProjectOut, ProjectPatch
from app.services.audit import audit
from app.services.quotas import usage_report
from app.services.serializers import deployment_dict, service_dict
from app.services.state_machine import FAILED

router = APIRouter(prefix="/api", tags=["projects"])


def _project_out(db: Session, p: Project) -> ProjectOut:
    count = db.scalar(select(func.count()).select_from(Service).where(
        Service.project_id == p.id, Service.deleted_at.is_(None))) or 0
    return ProjectOut(id=p.id, organization_id=p.organization_id, name=p.name, description=p.description,
                      service_count=count, created_at=p.created_at, updated_at=p.updated_at)


@router.patch("/orgs/{org_id}")
def rename_org(org_id: str, body: ProjectPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id, "admin")
    org = db.get(Organization, org_id)
    if body.name:
        org.name = body.name
        audit(db, "org.renamed", org_id=org_id, actor_id=user.id, name=body.name)
    db.commit()
    return {"id": org.id, "name": org.name, "slug": org.slug}


@router.get("/orgs/{org_id}/projects", response_model=list[ProjectOut])
def list_projects(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    rows = db.scalars(select(Project).where(Project.organization_id == org_id, Project.deleted_at.is_(None))
                      .order_by(Project.created_at.desc())).all()
    return [_project_out(db, p) for p in rows]


@router.post("/orgs/{org_id}/projects", response_model=ProjectOut, status_code=201)
def create_project(org_id: str, body: ProjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    p = Project(organization_id=org_id, name=body.name.strip(), description=body.description.strip())
    db.add(p)
    db.flush()
    audit(db, "project.created", org_id=org_id, actor_id=user.id, target_type="project", target_id=p.id)
    db.commit()
    return _project_out(db, p)


@router.get("/projects/{project_id}")
def get_project_detail(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_project(db, user, project_id)
    services = db.scalars(select(Service).where(Service.project_id == p.id, Service.deleted_at.is_(None))
                          .order_by(Service.created_at)).all()
    return {**_project_out(db, p).model_dump(), "services": [service_dict(s) for s in services]}


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, body: ProjectPatch, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    p = get_project(db, user, project_id)
    if body.name is not None:
        p.name = body.name.strip()
    if body.description is not None:
        p.description = body.description.strip()
    audit(db, "project.updated", org_id=p.organization_id, actor_id=user.id, target_type="project", target_id=p.id)
    db.commit()
    return _project_out(db, p)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_project(db, user, project_id, "admin")
    active = db.scalar(select(func.count()).select_from(Service).where(
        Service.project_id == p.id, Service.deleted_at.is_(None))) or 0
    if active:
        raise HTTPException(409, "Delete this project's services first")
    p.deleted_at = utcnow()
    audit(db, "project.deleted", org_id=p.organization_id, actor_id=user.id, target_type="project", target_id=p.id)
    db.commit()
    return Response(status_code=204)


@router.get("/orgs/{org_id}/overview")
def overview(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    services = db.scalars(select(Service).where(Service.organization_id == org_id, Service.deleted_at.is_(None))
                          .order_by(Service.updated_at.desc())).all()
    acct, lines = usage_report(db, org_id)
    since = acct.current_period_start
    total = db.scalar(select(func.count()).select_from(Deployment).where(Deployment.organization_id == org_id)) or 0
    failed = db.scalar(select(func.count()).select_from(Deployment).where(
        Deployment.organization_id == org_id, Deployment.status == FAILED, Deployment.created_at >= since)) or 0
    names = {s.id: s.name for s in services}
    recent = db.scalars(select(Deployment).where(Deployment.organization_id == org_id)
                        .order_by(Deployment.created_at.desc()).limit(8)).all()
    activity = db.scalars(select(AuditLog).where(AuditLog.organization_id == org_id,
                                                 AuditLog.created_at >= utcnow() - timedelta(days=30))
                          .order_by(AuditLog.created_at.desc()).limit(10)).all()
    db.commit()  # persist a billing-period rollover if one happened
    return {
        "services": {"total": len(services), "live": sum(1 for s in services if s.status == "live")},
        "deployments": {"total": total, "failed_this_period": failed},
        "period": {"start": acct.current_period_start, "end": acct.current_period_end},
        "usage": [line.__dict__ for line in lines],
        "service_health": [{"id": s.id, "name": s.name, "status": s.status, "url": service_dict(s)["url"]}
                           for s in services],
        "recent_deployments": [deployment_dict(d, names.get(d.service_id)) for d in recent],
        "recent_activity": [{"id": a.id, "action": a.action, "target_type": a.target_type,
                             "target_id": a.target_id, "created_at": a.created_at} for a in activity],
    }
