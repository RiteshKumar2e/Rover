from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import AuditLog, Notification


def audit(db: Session, action: str, *, org_id: str | None = None, actor_id: str | None = None,
          target_type: str | None = None, target_id: str | None = None, ip: str | None = None,
          **details) -> None:
    db.add(AuditLog(organization_id=org_id, actor_user_id=actor_id, action=action, target_type=target_type,
                    target_id=target_id, ip_address=ip, details=details))


def notify(db: Session, user_id: str, kind: str, title: str, body: str = "", *, org_id: str | None = None,
           link: str | None = None) -> None:
    db.add(Notification(user_id=user_id, organization_id=org_id, kind=kind, title=title, body=body, link=link))
