"""Admin portal: who uses this Rover installation, what they run, and the operator's tools to act on it.

Admins only. Account facts, counts and usage; never credentials: no password hashes, session tokens,
IP addresses, environment variables or repository contents. Every admin view and action is audit-logged."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import admin_user, is_platform_admin
from app.api.routes.auth import NO_PASSWORD, _resend_wait, _send_verification
from app.core.db import get_db
from app.models import (AuditLog, BillingAccount, ContactMessage, Deployment, GitHubInstallation, OAuthAccount,
                        Organization, OrganizationMember, Plan, PlanEntitlement, Project, RepositoryConnection,
                        Service, ServiceMetric, UsageRecord, User, UserSession)
from app.models.base import utcnow
from app.security.sessions import revoke_all_sessions
from app.services import project_lifecycle as lifecycle
from app.services import state_machine as sm
from app.services.audit import audit
from app.services.quotas import METERED, _bandwidth_metered, _line, ensure_billing_account, usage_report
from app.services.serializers import failure_stage, service_url

router = APIRouter(prefix="/api", tags=["admin"])

# The quotas that are consumed over a billing period (shown per user in the list).
USAGE_KEYS = ("instance_hours", "build_minutes", "bandwidth_gb")
# Audit details that identify a person's network location are not shown in the portal.
HIDDEN_DETAILS = {"ip", "ip_address"}


def _per(db: Session, stmt) -> dict[str, int]:
    return {key: int(n) for key, n in db.execute(stmt).all()}


def _aware(ts: datetime | None, now: datetime) -> datetime | None:
    return ts if ts is None or ts.tzinfo else ts.replace(tzinfo=now.tzinfo)


def _user_rows(db: Session, only: str | None = None) -> list[dict]:
    """One row per user with sign-in facts, what they run and this period's usage, in a fixed number of
    queries (no per-user round trips: each one costs ~80 ms against Turso)."""
    now = utcnow()
    members: dict[str, list[tuple[str, str]]] = defaultdict(list)  # user -> [(org, role)]
    q = select(OrganizationMember.user_id, OrganizationMember.organization_id, OrganizationMember.role)
    for user_id, org_id, role in db.execute(q.where(OrganizationMember.user_id == only) if only else q):
        members[user_id].append((org_id, role))
    personal = set(db.scalars(select(Organization.id).where(Organization.is_personal.is_(True))))

    projects = _per(db, select(Project.organization_id, func.count()).where(Project.deleted_at.is_(None))
                    .group_by(Project.organization_id))
    services = _per(db, select(Service.organization_id, func.count()).where(Service.deleted_at.is_(None))
                    .group_by(Service.organization_id))
    live = _per(db, select(Service.organization_id, func.count()).where(
        Service.deleted_at.is_(None), Service.status == "live").group_by(Service.organization_id))
    deploys = _per(db, select(Deployment.organization_id, func.count()).group_by(Deployment.organization_id))
    failed = _per(db, select(Deployment.organization_id, func.count()).where(Deployment.status == sm.FAILED)
                  .group_by(Deployment.organization_id))
    last_deploy = dict(db.execute(select(Deployment.organization_id, func.max(Deployment.created_at))
                                  .group_by(Deployment.organization_id)).all())
    github = _per(db, select(GitHubInstallation.organization_id, func.count())
                  .where(GitHubInstallation.suspended_at.is_(None)).group_by(GitHubInstallation.organization_id))
    # Highest container CPU in the last hour (100 = one full core): a crypto miner shows up here first.
    cpu_peak = dict(db.execute(select(Service.organization_id, func.max(ServiceMetric.cpu_percent))
                               .join(Service, Service.id == ServiceMetric.service_id)
                               .where(ServiceMetric.ts >= now - timedelta(hours=1))
                               .group_by(Service.organization_id)).all())

    accounts = {org: (plan_id, start) for org, plan_id, start in db.execute(
        select(BillingAccount.organization_id, BillingAccount.plan_id, BillingAccount.current_period_start))}
    plan_names = dict(db.execute(select(Plan.id, Plan.name)).all())
    limits: dict[str, dict[str, int]] = defaultdict(dict)
    for plan_id, key, value in db.execute(select(PlanEntitlement.plan_id, PlanEntitlement.key, PlanEntitlement.value)):
        limits[plan_id][key] = value
    used: dict[tuple[str, str], int] = {}  # (org, metric) -> quantity in the org's current period
    for org, metric, start, total in db.execute(
            select(UsageRecord.organization_id, UsageRecord.metric, UsageRecord.period_start,
                   func.sum(UsageRecord.quantity))
            .group_by(UsageRecord.organization_id, UsageRecord.metric, UsageRecord.period_start)):
        acct = accounts.get(org)
        if acct and _aware(start, now) == _aware(acct[1], now):
            used[(org, metric)] = int(total)
    metered_bandwidth = _bandwidth_metered()

    providers: dict[str, list[str]] = defaultdict(list)
    for user_id, provider in db.execute(select(OAuthAccount.user_id, OAuthAccount.provider)
                                        .order_by(OAuthAccount.provider)):
        if provider not in providers[user_id]:
            providers[user_id].append(provider)
    last_sign_in = dict(db.execute(select(UserSession.user_id, func.max(UserSession.created_at))
                                   .group_by(UserSession.user_id)).all())
    active_sessions = _per(db, select(UserSession.user_id, func.count()).where(
        UserSession.revoked_at.is_(None), UserSession.expires_at > now).group_by(UserSession.user_id))

    rows = []
    users = select(User).order_by(User.created_at.desc())
    for u in db.scalars(users.where(User.id == only) if only else users):
        orgs = [org for org, _ in members.get(u.id, [])]
        own = next((org for org in orgs if org in personal), orgs[0] if orgs else None)
        usage = []
        if own and own in accounts:
            plan_id = accounts[own][0]
            for key in USAGE_KEYS:
                if key not in limits[plan_id]:
                    continue
                metric, div = METERED[key]
                if metric == "bandwidth_bytes" and not metered_bandwidth and (own, metric) not in used:
                    usage.append(_line(key, limits[plan_id][key], None).__dict__)
                else:
                    usage.append(_line(key, limits[plan_id][key], used.get((own, metric), 0) / div).__dict__)
        peaks = [cpu_peak[o] for o in orgs if cpu_peak.get(o) is not None]
        rows.append({
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "created_at": u.created_at,
            "email_verified": u.email_verified_at is not None,
            "is_admin": is_platform_admin(u),
            "deleted": u.deleted_at is not None,
            "suspended": u.suspended_at is not None,
            "suspended_at": u.suspended_at,
            "suspended_reason": u.suspended_reason,
            "sign_in_methods": ([] if u.password_hash == NO_PASSWORD else ["password"]) + providers.get(u.id, []),
            "last_sign_in_at": last_sign_in.get(u.id),
            "active_sessions": active_sessions.get(u.id, 0),
            "plan": plan_names.get(accounts[own][0]) if own in accounts else None,
            "workspaces": len(orgs),
            "projects": sum(projects.get(o, 0) for o in orgs),
            "services": sum(services.get(o, 0) for o in orgs),
            "live_services": sum(live.get(o, 0) for o in orgs),
            "deployments": sum(deploys.get(o, 0) for o in orgs),
            "failed_deployments": sum(failed.get(o, 0) for o in orgs),
            "last_deploy_at": max((last_deploy[o] for o in orgs if last_deploy.get(o)), default=None),
            "github_connected": any(github.get(o) for o in orgs),
            "usage": usage,
            "cpu_peak_percent": round(max(peaks), 1) if peaks else None,
        })
    return rows


def _target(db: Session, user_id: str) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    return user


def _owned_orgs(db: Session, user_id: str) -> list[str]:
    return list(db.scalars(select(OrganizationMember.organization_id).where(
        OrganizationMember.user_id == user_id, OrganizationMember.role == "owner")))


def _details(details: dict | None) -> dict:
    return {k: v for k, v in (details or {}).items() if k not in HIDDEN_DETAILS}


# ---- users -------------------------------------------------------------------------------
@router.get("/admin/users")
def admin_users(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    now = utcnow()
    rows = _user_rows(db)

    def recent(ts) -> bool:
        return ts is not None and _aware(ts, now) >= now - timedelta(days=7)

    current = [r for r in rows if not r["deleted"]]
    summary = {
        "users": len(current),
        "verified": sum(r["email_verified"] for r in current),
        "new_last_7_days": sum(recent(r["created_at"]) for r in current),
        "active_last_7_days": sum(recent(r["last_sign_in_at"]) for r in current),
        "with_live_services": sum(r["live_services"] > 0 for r in current),
        "github_connected": sum(r["github_connected"] for r in current),
        "suspended": sum(r["suspended"] for r in current),
        "near_or_over_limit": sum(any(u["state"] in ("warning", "exceeded") for u in r["usage"]) for r in current),
    }
    # Looking at other people's account data is itself recorded.
    audit(db, "admin.users_viewed", actor_id=admin.id, target_type="user")
    db.commit()
    return {"summary": summary, "users": rows}


@router.get("/admin/users/{user_id}")
def admin_user_detail(user_id: str, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    user = _target(db, user_id)
    row = _user_rows(db, only=user.id)[0]
    memberships = db.execute(select(OrganizationMember.role, Organization)
                             .join(Organization, Organization.id == OrganizationMember.organization_id)
                             .where(OrganizationMember.user_id == user.id)).all()
    org_ids = [org.id for _, org in memberships]
    own = next((org.id for _, org in memberships if org.is_personal), org_ids[0] if org_ids else None)
    plan_of = dict(db.execute(select(BillingAccount.organization_id, Plan.name)
                              .join(Plan, Plan.id == BillingAccount.plan_id)
                              .where(BillingAccount.organization_id.in_(org_ids))).all()) if org_ids else {}

    projects = db.scalars(select(Project).where(Project.organization_id.in_(org_ids), Project.deleted_at.is_(None))
                          .order_by(Project.created_at.desc())).all() if org_ids else []
    project_names = {p.id: p.name for p in projects}
    svcs = db.scalars(select(Service).where(Service.organization_id.in_(org_ids), Service.deleted_at.is_(None))
                      .order_by(Service.created_at.desc())).all() if org_ids else []
    repos = dict(db.execute(select(RepositoryConnection.service_id, RepositoryConnection.repo_full_name)
                            .where(RepositoryConnection.service_id.in_([s.id for s in svcs]))).all()) if svcs else {}
    names = {s.id: s.name for s in svcs}
    deps = db.scalars(select(Deployment).where(Deployment.organization_id.in_(org_ids))
                      .order_by(Deployment.created_at.desc()).limit(20)).all() if org_ids else []
    if any(d.service_id not in names for d in deps):  # deploys of services deleted since
        names.update(dict(db.execute(select(Service.id, Service.name).where(
            Service.id.in_([d.service_id for d in deps if d.service_id not in names]))).all()))
    activity = db.scalars(select(AuditLog).where(or_(
        AuditLog.actor_user_id == user.id, (AuditLog.target_type == "user") & (AuditLog.target_id == user.id)))
        .order_by(AuditLog.created_at.desc()).limit(30)).all()

    audit(db, "admin.user_viewed", actor_id=admin.id, target_type="user", target_id=user.id)
    usage = [line.__dict__ for line in usage_report(db, own)[1]] if own else []
    db.commit()
    return {
        **row,
        "workspaces_list": [{"id": org.id, "name": org.name, "role": role, "is_personal": org.is_personal,
                             "plan": plan_of.get(org.id)} for role, org in memberships],
        "projects_list": [{"id": p.id, "name": p.name, "status": p.lifecycle_status, "created_at": p.created_at}
                          for p in projects],
        "services_list": [{"id": s.id, "name": s.name, "status": s.status, "region": s.region, "url": service_url(s),
                           "repository": repos.get(s.id), "project": project_names.get(s.project_id),
                           "created_at": s.created_at, "last_active_at": s.last_active_at} for s in svcs],
        "deployments_list": [{"id": d.id, "service_name": names.get(d.service_id), "status": d.status,
                              "trigger": d.trigger, "commit_sha": d.commit_sha, "commit_message": d.commit_message,
                              "error_message": (d.error_message or "")[:500] or None, "failure_stage": failure_stage(d),
                              "created_at": d.created_at} for d in deps],
        "usage_lines": usage,
        "activity": [{"id": a.id, "action": a.action, "target_type": a.target_type, "by_admin": a.actor_user_id != user.id,
                      "details": _details(a.details), "created_at": a.created_at} for a in activity],
        "plans": [{"slug": p.slug, "name": p.name} for p in db.scalars(select(Plan).order_by(Plan.sort_order))],
    }


class SuspendIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/admin/users/{user_id}/suspend")
def suspend_user(user_id: str, body: SuspendIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Block sign-in, end every session and suspend the user's own projects (their apps stop)."""
    user = _target(db, user_id)
    if user.id == admin.id:
        raise HTTPException(400, "You cannot suspend your own account")
    if is_platform_admin(user):
        raise HTTPException(400, "Admins cannot be suspended. Remove their admin rights first.")
    if user.suspended_at is not None:
        raise HTTPException(409, "This account is already suspended")
    user.suspended_at, user.suspended_reason = utcnow(), body.reason.strip()
    revoke_all_sessions(db, user.id)
    db.commit()  # the account is blocked even if stopping an app below fails

    stopped, warnings = [], []
    owned = _owned_orgs(db, user.id)
    for project in db.scalars(select(Project).where(Project.organization_id.in_(owned), Project.deleted_at.is_(None),
                                                    Project.lifecycle_status == lifecycle.ACTIVE)).all() if owned else []:
        try:
            lifecycle.suspend(db, project, admin.id)
            stopped.append(project.id)
        except HTTPException as exc:
            db.rollback()
            warnings.append(f"{project.name}: {exc.detail}")
    audit(db, "admin.user_suspended", actor_id=admin.id, target_type="user", target_id=user.id,
          reason=user.suspended_reason, projects=stopped, warnings=warnings)
    db.commit()
    return {"suspended": True, "projects_suspended": len(stopped), "warnings": warnings}


@router.post("/admin/users/{user_id}/unsuspend")
def unsuspend_user(user_id: str, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Allow sign-in again and resume the projects the suspension stopped (not ones the user had paused)."""
    user = _target(db, user_id)
    if user.suspended_at is None:
        raise HTTPException(409, "This account is not suspended")
    user.suspended_at, user.suspended_reason = None, None
    db.commit()
    last = db.scalar(select(AuditLog).where(AuditLog.action == "admin.user_suspended", AuditLog.target_id == user.id)
                     .order_by(AuditLog.created_at.desc()).limit(1))
    resumed, warnings = [], []
    for project_id in (last.details or {}).get("projects", []) if last else []:
        project = db.get(Project, project_id)
        if project is None or project.deleted_at is not None or project.lifecycle_status != lifecycle.SUSPENDED:
            continue
        try:
            lifecycle.resume(db, project, admin.id)
            resumed.append(project.id)
        except HTTPException as exc:
            db.rollback()
            warnings.append(f"{project.name}: {exc.detail}")
    audit(db, "admin.user_unsuspended", actor_id=admin.id, target_type="user", target_id=user.id,
          projects=resumed, warnings=warnings)
    db.commit()
    return {"suspended": False, "projects_resumed": len(resumed), "warnings": warnings}


@router.post("/admin/users/{user_id}/sign-out")
def sign_out_user(user_id: str, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    user = _target(db, user_id)
    active = db.scalar(select(func.count()).select_from(UserSession).where(
        UserSession.user_id == user.id, UserSession.revoked_at.is_(None))) or 0
    revoke_all_sessions(db, user.id)
    audit(db, "admin.user_signed_out", actor_id=admin.id, target_type="user", target_id=user.id, sessions=active)
    db.commit()
    return {"sessions_ended": int(active)}


@router.post("/admin/users/{user_id}/resend-verification", status_code=202)
def resend_user_verification(user_id: str, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    user = _target(db, user_id)
    if user.email_verified_at is not None:
        raise HTTPException(409, "This email address is already verified")
    wait = _resend_wait(db, user, "verify_otp")
    if wait:
        raise HTTPException(429, f"A code was sent recently. Try again in {wait}s.")
    _send_verification(db, user)
    audit(db, "admin.verification_resent", actor_id=admin.id, target_type="user", target_id=user.id)
    db.commit()
    return {"status": "sent"}


class PlanIn(BaseModel):
    plan_slug: str = Field(min_length=1, max_length=64)


@router.put("/admin/users/{user_id}/plan")
def set_user_plan(user_id: str, body: PlanIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Move every workspace the user owns to a plan. Instance size changes apply on each service's next deploy."""
    user = _target(db, user_id)
    plan = db.scalar(select(Plan).where(Plan.slug == body.plan_slug))
    if plan is None:
        raise HTTPException(404, "Plan not found")
    owned = _owned_orgs(db, user.id)
    if not owned:
        raise HTTPException(409, "This user owns no workspace")
    for org_id in owned:
        ensure_billing_account(db, org_id).plan_id = plan.id
    audit(db, "admin.user_plan_changed", actor_id=admin.id, target_type="user", target_id=user.id,
          plan=plan.slug, workspaces=len(owned))
    db.commit()
    return {"plan": plan.name, "workspaces": len(owned)}


# ---- contact messages ----------------------------------------------------------------------
CONTACT_STATUSES = ("new", "read", "resolved")


@router.get("/admin/contact-messages")
def contact_messages(status: str | None = Query(None), admin: User = Depends(admin_user),
                     db: Session = Depends(get_db)):
    q = select(ContactMessage).order_by(ContactMessage.created_at.desc()).limit(200)
    if status:
        q = q.where(ContactMessage.status == status)
    counts = _per(db, select(ContactMessage.status, func.count()).group_by(ContactMessage.status))
    return {
        "counts": {s: counts.get(s, 0) for s in CONTACT_STATUSES},
        "messages": [{"id": m.id, "name": m.name, "email": m.email, "topic": m.topic, "message": m.message,
                      "status": m.status, "created_at": m.created_at} for m in db.scalars(q)],
    }


class ContactPatch(BaseModel):
    status: str = Field(pattern="^(new|read|resolved)$")


@router.patch("/admin/contact-messages/{message_id}")
def update_contact_message(message_id: str, body: ContactPatch, admin: User = Depends(admin_user),
                           db: Session = Depends(get_db)):
    msg = db.get(ContactMessage, message_id)
    if msg is None:
        raise HTTPException(404, "Message not found")
    msg.status = body.status
    audit(db, "admin.contact_message_updated", actor_id=admin.id, target_type="contact_message",
          target_id=msg.id, status=body.status)
    db.commit()
    return {"id": msg.id, "status": msg.status}


# ---- audit log ----------------------------------------------------------------------------
@router.get("/admin/audit")
def audit_log(action: str | None = Query(None, max_length=64), user: str | None = Query(None, max_length=320),
              limit: int = Query(100, ge=1, le=500), admin: User = Depends(admin_user),
              db: Session = Depends(get_db)):
    """Everything recorded on this installation, newest first. ``action`` matches part of the action name
    (e.g. "login", "admin."), ``user`` part of the actor's email."""
    q = (select(AuditLog, User.email, Organization.name)
         .outerjoin(User, User.id == AuditLog.actor_user_id)
         .outerjoin(Organization, Organization.id == AuditLog.organization_id)
         .order_by(AuditLog.created_at.desc()).limit(limit))
    if action:
        q = q.where(AuditLog.action.contains(action.strip().lower()))
    if user:
        q = q.where(User.email.contains(user.strip().lower()))
    return {"entries": [{"id": a.id, "action": a.action, "actor_email": email, "workspace": org_name,
                         "target_type": a.target_type, "target_id": a.target_id, "details": _details(a.details),
                         "created_at": a.created_at} for a, email, org_name in db.execute(q)]}
