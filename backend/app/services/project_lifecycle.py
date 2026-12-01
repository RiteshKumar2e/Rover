"""Project suspend / resume: the control-plane half.

A project operation records, per service, what has to happen and what actually happened. Services
that are running get a worker job on their own region's queue (``project_service_operation``);
the worker stops or starts the real container, verifies the result with ``docker inspect`` (and a
health check on resume), and reports back on the item. The operation finishes only when every
item has a result, so the project reads "Suspended" / "Active" only once Docker agrees.

Project ``lifecycle_status``::

    active ──suspend──► suspending ──all stopped──► suspended ──resume──► resuming ──all healthy──► active
                             └──some failed──► suspend_failed      └──some failed──► resume_failed
    suspend_failed / resume_failed: suspend again (retry) or resume. Nothing is ever deleted.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Deployment, Project, ProjectOperation, ProjectOperationItem, Service
from app.models.base import utcnow
from app.services.audit import audit
from app.services.state_machine import IN_PROGRESS
from app.workers.queue import QueueUnavailable, enqueue

ACTIVE, SUSPENDING, SUSPENDED, RESUMING = "active", "suspending", "suspended", "resuming"
SUSPEND_FAILED, RESUME_FAILED = "suspend_failed", "resume_failed"
BUSY = (SUSPENDING, RESUMING)
# Statuses that have a container which may be running and must be stopped on suspend.
HAS_CONTAINER = ("live", "failed")
# An operation with no word from the worker for this long is closed as failed (worker crash, lost job).
STALE_AFTER = timedelta(minutes=15)
WORKER_JOB = "project_service_operation"


def project_services(db: Session, project_id: str) -> list[Service]:
    return list(db.scalars(select(Service).where(Service.project_id == project_id, Service.deleted_at.is_(None))
                           .order_by(Service.created_at)))


def current_operation(db: Session, project: Project) -> ProjectOperation | None:
    return db.get(ProjectOperation, project.lifecycle_operation_id) if project.lifecycle_operation_id else None


def require_active(project: Project) -> None:
    """Deploys, starts and new services are refused unless the project is active."""
    if project.lifecycle_status == ACTIVE:
        return
    msg = {
        SUSPENDED: "This project is suspended. Resume it in Project settings first.",
        SUSPENDING: "This project is being suspended.",
        RESUMING: "This project is being resumed. Try again when it is active.",
        SUSPEND_FAILED: "This project's suspension did not finish. Retry it or resume the project first.",
        RESUME_FAILED: "This project's resume did not finish. Retry the resume first.",
    }.get(project.lifecycle_status, f"This project is {project.lifecycle_status}.")
    raise HTTPException(409, msg)


def _claim(db: Session, project: Project, allowed: tuple[str, ...], target: str) -> bool:
    """Atomically move the project into ``target`` (compare-and-set). Two concurrent requests can
    both read "active"; only one UPDATE matches, so only one operation is ever started."""
    res = db.execute(update(Project).where(Project.id == project.id, Project.lifecycle_status.in_(allowed))
                     .values(lifecycle_status=target, updated_at=utcnow()))
    if res.rowcount != 1:
        db.rollback()
        return False
    project.lifecycle_status = target
    return True


def expire_stale(db: Session, project: Project) -> None:
    """Close an operation the worker never finished (crash, lost job, database error mid-way)."""
    if project.lifecycle_status not in BUSY:
        return
    op = current_operation(db, project)
    if op is not None and op.status == "running":
        started = op.created_at if op.created_at.tzinfo else op.created_at.replace(tzinfo=utcnow().tzinfo)
        if utcnow() - started < STALE_AFTER:
            return
    if op is not None and op.status == "running":
        for item in op.items:
            if item.status == "pending":
                item.status, item.detail = "failed", "No result from the worker in time (worker offline or crashed)"
        db.commit()
        finalize(db, op.id)
    else:  # status says busy but no running operation: repair it
        project.lifecycle_status = SUSPEND_FAILED if project.lifecycle_status == SUSPENDING else RESUME_FAILED
        db.commit()
    db.refresh(project)


def _require_workers(db: Session, services: list[Service]) -> None:
    from app.services.regions import ONLINE

    online = ONLINE()
    offline = sorted({s.region for s in services if s.region not in online})
    if offline:
        raise HTTPException(503, f"No Rover worker is online for region {', '.join(offline)}. Nothing was changed; "
                                 "start the worker and try again.")


def _dispatch(db: Session, op: ProjectOperation) -> None:
    """Send each pending item to its service's region. A refused hand-off fails that item honestly."""
    for item in [i for i in op.items if i.status == "pending"]:
        svc = db.get(Service, item.service_id)
        try:
            enqueue(WORKER_JOB, region=svc.region, job_id=item.id, item_id=item.id)
        except QueueUnavailable as exc:
            item.status, item.detail = "failed", f"Could not hand off to the worker: {exc}"
            db.commit()
    finalize(db, op.id)


def suspend(db: Session, project: Project, actor_id: str) -> tuple[ProjectOperation | None, bool]:
    """Start suspending ``project``. Returns (operation, started). Idempotent: suspending a suspended
    or suspending project returns the existing operation."""
    expire_stale(db, project)
    if project.lifecycle_status in (SUSPENDED, SUSPENDING):
        return current_operation(db, project), False
    if project.lifecycle_status == RESUMING:
        raise HTTPException(409, "This project is being resumed. Wait for it to finish, then suspend it.")

    services = project_services(db, project.id)
    busy = [s.name for s in services if s.status == "deploying"]
    busy += [s.name for s in services if s.name not in busy and db.scalar(
        select(func.count()).select_from(Deployment).where(Deployment.service_id == s.id,
                                                           Deployment.status.in_(IN_PROGRESS)))]
    if busy:
        raise HTTPException(409, f"{', '.join(busy)} {'is' if len(busy) == 1 else 'are'} deploying. "
                                 "Wait for the deploy to finish or cancel it, then suspend the project.")
    to_stop = [s for s in services if s.status in HAS_CONTAINER and s.current_deployment_id]
    _require_workers(db, to_stop)

    if not _claim(db, project, (ACTIVE, SUSPEND_FAILED, RESUME_FAILED), SUSPENDING):
        raise HTTPException(409, "Another suspend or resume of this project just started. Refresh to see it.")
    op = ProjectOperation(project_id=project.id, organization_id=project.organization_id, kind="suspend",
                          actor_id=actor_id)
    db.add(op)
    db.flush()
    for s in services:
        if s.status == "suspended":  # left over from an earlier, partly failed suspension
            op.items.append(ProjectOperationItem(service_id=s.id, prior_status=s.status_before_suspend or "stopped",
                                                 action="none", status="done", detail="Already suspended"))
        elif s in to_stop:
            op.items.append(ProjectOperationItem(service_id=s.id, prior_status=s.status, action="stop"))
        else:  # created / stopped: nothing runs; record it so resume leaves it exactly as it was
            op.items.append(ProjectOperationItem(service_id=s.id, prior_status=s.status, action="none", status="done",
                                                 detail="Was not running; stays stopped"))
            s.status_before_suspend, s.status = s.status, "suspended"
    project.lifecycle_operation_id = op.id
    audit(db, "project.suspend_requested", org_id=project.organization_id, actor_id=actor_id,
          target_type="project", target_id=project.id, services=len(services), running=len(to_stop))
    db.commit()
    _dispatch(db, op)
    db.refresh(project)
    return op, True


def resume(db: Session, project: Project, actor_id: str) -> tuple[ProjectOperation | None, bool]:
    """Start resuming ``project``: only services that were running before the suspension are started."""
    expire_stale(db, project)
    if project.lifecycle_status in (ACTIVE, RESUMING):
        return current_operation(db, project), False
    if project.lifecycle_status == SUSPENDING:
        raise HTTPException(409, "This project is being suspended. Wait for it to finish, then resume it.")

    services = [s for s in project_services(db, project.id) if s.status == "suspended"]
    to_start = [s for s in services if (s.status_before_suspend or "stopped") in HAS_CONTAINER
                and s.current_deployment_id]
    _require_workers(db, to_start)

    if not _claim(db, project, (SUSPENDED, SUSPEND_FAILED, RESUME_FAILED), RESUMING):
        raise HTTPException(409, "Another suspend or resume of this project just started. Refresh to see it.")
    op = ProjectOperation(project_id=project.id, organization_id=project.organization_id, kind="resume",
                          actor_id=actor_id)
    db.add(op)
    db.flush()
    for s in services:
        prior = s.status_before_suspend or "stopped"
        if s in to_start:
            op.items.append(ProjectOperationItem(service_id=s.id, prior_status=prior, action="start"))
        else:
            op.items.append(ProjectOperationItem(service_id=s.id, prior_status=prior, action="none", status="done",
                                                 detail="Was not running before the suspension; left stopped"))
            s.status, s.status_before_suspend = prior, None
    project.lifecycle_operation_id = op.id
    audit(db, "project.resume_requested", org_id=project.organization_id, actor_id=actor_id,
          target_type="project", target_id=project.id, services=len(services), starting=len(to_start))
    db.commit()
    _dispatch(db, op)
    db.refresh(project)
    return op, True


def finalize(db: Session, op_id: str) -> None:
    """Close the operation once every item has a result. Safe to call from any worker or the API:
    the compare-and-set on ``status='running'`` lets exactly one caller finish it."""
    db.expire_all()
    op = db.get(ProjectOperation, op_id)
    if op is None or op.status != "running" or any(i.status == "pending" for i in op.items):
        return
    failed = [i for i in op.items if i.status == "failed"]
    acted = [i for i in op.items if i.action != "none"]
    status = "succeeded" if not failed else ("failed" if len(failed) == len(acted) else "partial")
    res = db.execute(update(ProjectOperation).where(ProjectOperation.id == op_id, ProjectOperation.status == "running")
                     .values(status=status, finished_at=utcnow(), updated_at=utcnow(),
                             error=f"{len(failed)} of {len(op.items)} service(s) failed" if failed else None))
    if res.rowcount != 1:
        db.rollback()
        return
    project = db.get(Project, op.project_id)
    if project is not None and project.lifecycle_operation_id == op_id:
        if op.kind == "suspend":
            project.lifecycle_status = SUSPEND_FAILED if failed else SUSPENDED
            project.suspended_at = None if failed else utcnow()
        else:
            project.lifecycle_status = RESUME_FAILED if failed else ACTIVE
            if not failed:
                project.suspended_at = None
        outcome = {"suspend": ("project.suspended", "project.suspend_failed"),
                   "resume": ("project.resumed", "project.resume_failed")}[op.kind][1 if failed else 0]
        audit(db, outcome, org_id=op.organization_id, actor_id=op.actor_id, target_type="project",
              target_id=op.project_id, operation_id=op.id, failed=len(failed))
    db.commit()


def operation_dict(db: Session, op: ProjectOperation | None) -> dict | None:
    if op is None:
        return None
    names = {s.id: s.name for s in db.scalars(select(Service).where(
        Service.id.in_([i.service_id for i in op.items])))} if op.items else {}
    return {
        "id": op.id, "kind": op.kind, "status": op.status, "error": op.error,
        "created_at": op.created_at, "finished_at": op.finished_at,
        "items": [{"service_id": i.service_id, "service_name": names.get(i.service_id), "prior_status": i.prior_status,
                   "action": i.action, "status": i.status, "detail": i.detail} for i in op.items],
    }
