"""Bot protection for public forms: honeypot field + optional Cloudflare Turnstile."""
from __future__ import annotations

import logging

import httpx
from fastapi import HTTPException, Request

from app.core.config import get_settings
from app.schemas.auth import AntiSpam
from app.security.ratelimit import client_ip

log = logging.getLogger("rover.antispam")
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def _verify_turnstile(token: str, ip: str) -> bool:
    try:
        r = httpx.post(VERIFY_URL, timeout=8, data={
            "secret": get_settings().turnstile_secret_key, "response": token, "remoteip": ip})
        return bool(r.json().get("success"))
    except Exception as exc:  # fail closed: no verification, no account
        log.warning("Turnstile verification error: %s", exc)
        return False


# Swappable in tests.
VERIFY = _verify_turnstile


def check(body: AntiSpam, request: Request) -> bool:
    """Return False for honeypot hits (caller responds vaguely); raise 400 on failed captcha."""
    if body.website.strip():
        log.info("honeypot triggered from %s", client_ip(request))
        return False
    if get_settings().turnstile_secret_key:
        if not body.captcha_token or not VERIFY(body.captcha_token, client_ip(request)):
            raise HTTPException(400, "Please complete the verification challenge")
    return True
