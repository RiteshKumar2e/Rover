"""Operator alerts: email ALERT_INBOX when any user's deploy fails or warns, or a service action fails.

Only Rover's own messages count as warnings (log lines written with LogSink.step). Build output such as
"npm WARN deprecated" appears in almost every build and would turn every deploy into an email.
Alerts are best effort: a failed email is logged and never changes the deploy outcome.
"""
from __future__ import annotations

import logging

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Deployment, LogLine, Organization, OrganizationMember, Project, Service, User
from app.services import email_templates
from app.services.email import send_email
from app.workers.logsink import PLATFORM_PREFIX

log = logging.getLogger("rover.alerts")
LOG_TAIL = 25


def _inboxes() -> list[str]:
    return [a.strip() for a in get_settings().alert_inbox.split(",") if a.strip()]


def _who(user: User | None) -> str:
    return f"{user.name or '(no name)'} <{user.email}>" if user else ""


def _context(db, svc: Service) -> tuple[list[tuple[str, str]], str]:
    """Rows describing the service and its owner, plus the dashboard link."""
    org = db.get(Organization, svc.organization_id)
    project = db.get(Project, svc.project_id)
    owner = db.scalar(select(User).join(OrganizationMember, OrganizationMember.user_id == User.id).where(
        OrganizationMember.organization_id == svc.organization_id, OrganizationMember.role == "owner"))
    rows = [("Organization owner", _who(owner)),
            ("Owner user ID", owner.id if owner else ""),
            ("Organization", f"{org.name} ({org.slug})" if org else ""),
            ("Project", project.name if project else ""),
            ("Service", f"{svc.name} ({svc.slug})"),
            ("Service status", svc.status)]
    return rows, f"{get_settings().app_url.rstrip('/')}/dashboard/services/{svc.id}"


def _send(email: email_templates.Email) -> None:
    for to in _inboxes():
        try:
            send_email(to, email.subject, email.text, email.html)
        except Exception as exc:  # noqa: BLE001 - an alert must never break the caller
            log.warning("operator alert to inbox failed: %s", type(exc).__name__)


def deployment_alert(deployment_id: str) -> None:
    """After a deploy ends: an error email if it failed, a warning email if it went live with warnings."""
    if not _inboxes():
        return
    try:
        with SessionLocal() as db:
            dep = db.get(Deployment, deployment_id)
            svc = db.get(Service, dep.service_id) if dep else None
            if not dep or not svc or dep.status not in ("failed", "live"):
                return
            rows = db.scalars(select(LogLine).where(LogLine.deployment_id == deployment_id)
                              .order_by(LogLine.ts, LogLine.id)).all()
            warnings = list(dict.fromkeys(
                r.message.removeprefix(PLATFORM_PREFIX) for r in rows
                if r.message.startswith(PLATFORM_PREFIX) and r.level in ("warn", "error")))
            if dep.status == "live" and not warnings:
                return
            level = "error" if dep.status == "failed" else "warn"
            messages = ([f"Deploy failed: {dep.error_message or 'no reason recorded'}"] if level == "error" else []) \
                + warnings
            details, link = _context(db, svc)
            trigger_user = db.get(User, dep.created_by_id) if dep.created_by_id else None
            details += [("Deployed by", _who(trigger_user) or f"{dep.trigger} (automatic)"),
                        ("Deployment ID", dep.id),
                        ("Branch / commit", f"{dep.branch or '-'} @ {(dep.commit_sha or '-')[:12]}"),
                        ("Commit message", (dep.commit_message or "")[:200]),
                        ("Region", dep.region)]
            tail = [r.message[:300] for r in rows[-LOG_TAIL:]] if level == "error" else []
            verb = "deploy failed" if level == "error" else "deployed with warnings"
            email = email_templates.operator_alert(level=level, headline=f"{svc.name}: {verb}", messages=messages,
                                                   details=details, log_tail=tail, link=link)
    except Exception:  # noqa: BLE001
        log.exception("could not build the alert for deployment %s", deployment_id)
        return
    _send(email)


def service_alert(service_id: str, action: str, message: str) -> None:
    """A start, restart or stop of a running service failed."""
    if not _inboxes():
        return
    try:
        with SessionLocal() as db:
            svc = db.get(Service, service_id)
            if not svc:
                return
            details, link = _context(db, svc)
            details.append(("Action", action))
            email = email_templates.operator_alert(level="error", headline=f"{svc.name}: {action} failed",
                                                   messages=[message], details=details, log_tail=[], link=link)
    except Exception:  # noqa: BLE001
        log.exception("could not build the alert for service %s", service_id)
        return
    _send(email)
