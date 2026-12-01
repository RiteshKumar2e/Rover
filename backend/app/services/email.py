"""Transactional email. ``console`` backend logs the message (development only)."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

log = logging.getLogger("rover.email")
# Most recent messages, exposed to tests only.
OUTBOX: list[EmailMessage] = []


def send_email(to: str, subject: str, body: str, html: str | None = None) -> None:
    """``body`` is the plain-text version; ``html`` (optional) is shown by mail apps that support it."""
    s = get_settings()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.email_from, to, subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    if s.email_backend == "smtp":
        if not s.smtp_host:
            raise RuntimeError("EMAIL_BACKEND=smtp requires SMTP_HOST")
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
        return
    if s.is_production:
        raise RuntimeError("Console email backend is not allowed in production")
    OUTBOX.append(msg)
    del OUTBOX[:-20]
    log.warning("[console email] to=%s subject=%s\n%s", to, subject, body)
