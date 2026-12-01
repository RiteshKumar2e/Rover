from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import ContactMessage
from app.schemas.auth import AntiSpam
from app.security import antispam
from app.security.ratelimit import client_ip, hit
from app.services.email import send_email

router = APIRouter(prefix="/api", tags=["contact"])
log = logging.getLogger("rover.contact")


class ContactIn(AntiSpam):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    topic: Literal["sales", "support", "security", "feedback", "other"]
    message: str = Field(min_length=10, max_length=5000)

    @field_validator("name", "message")
    @classmethod
    def strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Required")
        return v


@router.post("/contact", status_code=202)
def contact(body: ContactIn, request: Request, db: Session = Depends(get_db)):
    if not hit(f"contact:{client_ip(request)}", 5, 3600):
        raise HTTPException(429, "Too many messages from this address. Try again later.")
    if not antispam.check(body, request, "contact"):
        return {"status": "received"}  # same answer for bots; nothing stored
    msg = ContactMessage(name=body.name, email=body.email.lower(), topic=body.topic, message=body.message,
                         ip_address=client_ip(request))
    db.add(msg)
    db.commit()
    # The message is stored first. `emailed` is true only when the SMTP server accepted the
    # notification; the development console backend never counts as delivery.
    s = get_settings()
    emailed = False
    if s.contact_inbox:
        try:
            send_email(s.contact_inbox, f"[Rover contact] {body.topic}: {body.name}",
                       f"From: {body.name} <{body.email}>\nTopic: {body.topic}\n\n{body.message}")
            emailed = s.email_backend == "smtp"
        except Exception as exc:  # stored either way; report the failure honestly
            log.warning("contact email failed: %s", type(exc).__name__)
    return {"status": "received", "id": msg.id, "emailed": emailed}
