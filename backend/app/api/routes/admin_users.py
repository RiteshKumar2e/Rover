"""Operator view of who uses this Rover installation: sign-ups, sign-in methods and what each user runs.

Admins only. Returns account facts and counts, never credentials: no password hashes, session tokens,
IP addresses, environment variables or repository contents."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import admin_user, is_platform_admin
from app.api.routes.auth import NO_PASSWORD  # accounts created through GitHub/Google have no password
from app.core.db import get_db
from app.models import (BillingAccount, Deployment, GitHubInstallation, OAuthAccount, Organization,
                        OrganizationMember, Plan, Project, Service, User, UserSession)
from app.models.base import utcnow
from app.services import state_machine as sm
from app.services.audit import audit

router = APIRouter(prefix="/api", tags=["admin"])

def _per_org(db: Session, stmt) -> dict[str, int]:
    return {org: int(n) for org, n in db.execute(stmt).all()}


@router.get("/admin/users")
def admin_users(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    now = utcnow()
    week_ago = now - timedelta(days=7)

    members: dict[str, list[tuple[str, str]]] = defaultdict(list)  # user -> [(org, role)]
    for user_id, org_id, role in db.execute(select(OrganizationMember.user_id, OrganizationMember.organization_id,
                                                   OrganizationMember.role)):
        members[user_id].append((org_id, role))
    personal = set(db.scalars(select(Organization.id).where(Organization.is_personal.is_(True))))

    projects = _per_org(db, select(Project.organization_id, func.count()).where(Project.deleted_at.is_(None))
                        .group_by(Project.organization_id))
    services = _per_org(db, select(Service.organization_id, func.count()).where(Service.deleted_at.is_(None))
                        .group_by(Service.organization_id))
    live = _per_org(db, select(Service.organization_id, func.count()).where(
        Service.deleted_at.is_(None), Service.status == "live").group_by(Service.organization_id))
    deploys = _per_org(db, select(Deployment.organization_id, func.count()).group_by(Deployment.organization_id))
    failed = _per_org(db, select(Deployment.organization_id, func.count()).where(Deployment.status == sm.FAILED)
                      .group_by(Deployment.organization_id))
    last_deploy = dict(db.execute(select(Deployment.organization_id, func.max(Deployment.created_at))
                                  .group_by(Deployment.organization_id)).all())
    github = _per_org(db, select(GitHubInstallation.organization_id, func.count())
                      .where(GitHubInstallation.suspended_at.is_(None)).group_by(GitHubInstallation.organization_id))
    plans = dict(db.execute(select(BillingAccount.organization_id, Plan.name)
                            .join(Plan, Plan.id == BillingAccount.plan_id)).all())

    providers: dict[str, list[str]] = defaultdict(list)
    for user_id, provider in db.execute(select(OAuthAccount.user_id, OAuthAccount.provider)
                                        .order_by(OAuthAccount.provider)):
        if provider not in providers[user_id]:
            providers[user_id].append(provider)
    last_sign_in = dict(db.execute(select(UserSession.user_id, func.max(UserSession.created_at))
                                   .group_by(UserSession.user_id)).all())
    active_sessions = _per_org(db, select(UserSession.user_id, func.count()).where(
        UserSession.revoked_at.is_(None), UserSession.expires_at > now).group_by(UserSession.user_id))

    rows = []
    for u in db.scalars(select(User).order_by(User.created_at.desc())):
        orgs = [org for org, _ in members.get(u.id, [])]
        own = next((org for org in orgs if org in personal), orgs[0] if orgs else None)
        last_dep = max((last_deploy[o] for o in orgs if last_deploy.get(o)), default=None)
        methods = ([] if u.password_hash == NO_PASSWORD else ["password"]) + providers.get(u.id, [])
        rows.append({
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "created_at": u.created_at,
            "email_verified": u.email_verified_at is not None,
            "is_admin": is_platform_admin(u),
            "deleted": u.deleted_at is not None,
            "sign_in_methods": methods,
            "last_sign_in_at": last_sign_in.get(u.id),
            "active_sessions": active_sessions.get(u.id, 0),
            "plan": plans.get(own) if own else None,
            "workspaces": len(orgs),
            "projects": sum(projects.get(o, 0) for o in orgs),
            "services": sum(services.get(o, 0) for o in orgs),
            "live_services": sum(live.get(o, 0) for o in orgs),
            "deployments": sum(deploys.get(o, 0) for o in orgs),
            "failed_deployments": sum(failed.get(o, 0) for o in orgs),
            "last_deploy_at": last_dep,
            "github_connected": any(github.get(o) for o in orgs),
        })

    def recent(ts) -> bool:
        return ts is not None and (ts if ts.tzinfo else ts.replace(tzinfo=now.tzinfo)) >= week_ago

    current = [r for r in rows if not r["deleted"]]
    summary = {
        "users": len(current),
        "verified": sum(r["email_verified"] for r in current),
        "new_last_7_days": sum(recent(r["created_at"]) for r in current),
        "active_last_7_days": sum(recent(r["last_sign_in_at"]) for r in current),
        "with_live_services": sum(r["live_services"] > 0 for r in current),
        "github_connected": sum(r["github_connected"] for r in current),
    }
    # Looking at other people's account data is itself recorded.
    audit(db, "admin.users_viewed", actor_id=admin.id, target_type="user", target_id=None)
    db.commit()
    return {"summary": summary, "users": rows}
