from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Organization, OrganizationMember, Project, Service, User
from app.security.sessions import SESSION_COOKIE, lookup_session

ROLE_RANK = {"member": 0, "admin": 1, "owner": 2}


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    sess = lookup_session(db, request.cookies.get(SESSION_COOKIE))
    if sess is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    user = db.get(User, sess.user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    return user


def verified_user(user: User = Depends(current_user)) -> User:
    """Running untrusted workloads requires a verified email (abuse prevention)."""
    if user.email_verified_at is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Verify your email address before deploying")
    return user


def is_platform_admin(user: User) -> bool:
    """An operator: flagged in the database, or listed in PLATFORM_ADMINS."""
    from app.core.config import get_settings

    return bool(user.is_admin) or get_settings().is_platform_admin_email(user.email)


def admin_user(user: User = Depends(current_user)) -> User:
    if not is_platform_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin only")
    return user


def membership(db: Session, user: User, org_id: str, min_role: str = "member") -> OrganizationMember:
    m = db.scalar(select(OrganizationMember).join(Organization).where(
        OrganizationMember.organization_id == org_id, OrganizationMember.user_id == user.id,
        Organization.deleted_at.is_(None)))
    # 404 rather than 403 so other organizations' resource IDs are not confirmed to exist.
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if ROLE_RANK[m.role] < ROLE_RANK[min_role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {min_role} role")
    return m


def get_project(db: Session, user: User, project_id: str, min_role: str = "member") -> Project:
    p = db.get(Project, project_id)
    if p is None or p.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    membership(db, user, p.organization_id, min_role)
    return p


def get_service(db: Session, user: User, service_id: str, min_role: str = "member") -> Service:
    s = db.get(Service, service_id)
    if s is None or s.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    membership(db, user, s.organization_id, min_role)
    return s
