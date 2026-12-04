from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_project, membership, verified_user
from app.core.db import get_db
from app.models import AuditLog, Deployment, Organization, Project, Service, User
from app.models.base import utcnow
from app.schemas.resources import ProjectIn, ProjectOut, ProjectPatch
from app.services import project_lifecycle as lifecycle
from app.services.audit import audit
from app.services.quotas import usage_report
from app.services.serializers import deployment_dict, service_dict
from app.services.state_machine import FAILED

router = APIRouter(prefix="/api", tags=["projects"])


def _project_out(db: Session, p: Project, count: int | None = None) -> ProjectOut:
    if count is None:
        count = db.scalar(select(func.count()).select_from(Service).where(
            Service.project_id == p.id, Service.deleted_at.is_(None))) or 0
    return ProjectOut(id=p.id, organization_id=p.organization_id, name=p.name, description=p.description,
                      service_count=count, lifecycle_status=p.lifecycle_status, suspended_at=p.suspended_at,
                      created_at=p.created_at, updated_at=p.updated_at)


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
    # One query for every project's service count (was one COUNT round trip per project).
    counts = (select(Service.project_id, func.count().label("n")).where(Service.deleted_at.is_(None))
              .group_by(Service.project_id).subquery())
    rows = db.execute(select(Project, func.coalesce(counts.c.n, 0))
                      .outerjoin(counts, counts.c.project_id == Project.id)
                      .where(Project.organization_id == org_id, Project.deleted_at.is_(None))
                      .order_by(Project.created_at.desc())).all()
    return [_project_out(db, p, n) for p, n in rows]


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
def delete_project(project_id: str, confirm: str = Query("", description="The project's exact name"),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_project(db, user, project_id, "admin")
    if confirm != p.name:
        raise HTTPException(400, "Type the project's exact name to confirm deletion.")
    if p.lifecycle_status in lifecycle.BUSY:
        raise HTTPException(409, "A suspend or resume of this project is in progress. Wait for it to finish.")
    # Only this project's own, not-yet-deleted services count; nothing else is touched or deleted here.
    names = [s.name for s in lifecycle.project_services(db, p.id)]
    if names:
        shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
        raise HTTPException(409, f"This project still has {len(names)} service{'s' if len(names) != 1 else ''} "
                                 f"({shown}). Delete {'them' if len(names) != 1 else 'it'} from each service's "
                                 "Settings first; deleting a project never deletes services silently.")
    p.deleted_at = utcnow()
    audit(db, "project.deleted", org_id=p.organization_id, actor_id=user.id, target_type="project", target_id=p.id,
          name=p.name)
    db.commit()
    return Response(status_code=204)


# ---- suspend / resume -------------------------------------------------------------------
def _lifecycle_out(db: Session, p: Project) -> dict:
    services = lifecycle.project_services(db, p.id)
    return {
        "project_id": p.id, "lifecycle_status": p.lifecycle_status, "suspended_at": p.suspended_at,
        "services": [{"id": s.id, "name": s.name, "status": s.status, "status_before_suspend": s.status_before_suspend}
                     for s in services],
        "operation": lifecycle.operation_dict(db, lifecycle.current_operation(db, p)),
    }


@router.get("/projects/{project_id}/lifecycle")
def project_lifecycle(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_project(db, user, project_id)
    lifecycle.expire_stale(db, p)
    return _lifecycle_out(db, p)


@router.post("/projects/{project_id}/suspend", status_code=202)
def suspend_project(project_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    p = get_project(db, user, project_id, "admin")
    lifecycle.suspend(db, p, user.id)
    return _lifecycle_out(db, p)


@router.post("/projects/{project_id}/resume", status_code=202)
def resume_project(project_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    p = get_project(db, user, project_id, "admin")
    lifecycle.resume(db, p, user.id)
    return _lifecycle_out(db, p)


@router.get("/orgs/{org_id}/overview")
def overview(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    services = db.scalars(select(Service).where(Service.organization_id == org_id, Service.deleted_at.is_(None))
                          .order_by(Service.updated_at.desc())).all()
    acct, lines = usage_report(db, org_id)
    since = acct.current_period_start
    # Only deployments of services that still exist. A deleted service's history stays in the database
    # (audit, billing usage) but no longer counts on the dashboard.
    existing = [s.id for s in services]
    of_existing = (Deployment.organization_id == org_id, Deployment.service_id.in_(existing))
    # Both counts in one round trip.
    total, failed = db.execute(select(
        func.count(),
        func.coalesce(func.sum(case((and_(Deployment.status == FAILED, Deployment.created_at >= since), 1), else_=0)), 0),
    ).select_from(Deployment).where(*of_existing)).one()
    names = {s.id: s.name for s in services}
    recent = db.scalars(select(Deployment).where(*of_existing)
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
