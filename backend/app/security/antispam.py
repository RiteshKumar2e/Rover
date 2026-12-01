"""Bot protection for public forms: honeypot field + optional Cloudflare Turnstile.

Turnstile tokens are verified server-side with Siteverify (never from the browser) and accepted only
when ``success`` is true, the ``action`` matches the form that sent it, and the ``hostname`` the
widget ran on is one of Rover's own (TURNSTILE_HOSTNAMES, or the hosts of APP_URL/CORS_ORIGINS).
Tokens are single-use; Cloudflare rejects a replay, so the frontend resets the widget after each submit.
"""
from __future__ import annotations

import logging

import httpx
from fastapi import HTTPException, Request

from app.core.config import get_settings
from app.schemas.auth import AntiSpam
from app.security.ratelimit import client_ip

log = logging.getLogger("rover.antispam")
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_TOKEN_LENGTH = 2048
# One action per protected form; the widget sends the same value (frontend Turnstile `action`).
ACTIONS = {"signup", "password_reset", "contact"}


def _verify_turnstile(token: str, ip: str) -> dict | None:
    """Raw Siteverify result, or None when Cloudflare could not be asked (fail closed)."""
    try:
        r = httpx.post(VERIFY_URL, timeout=10, data={
            "secret": get_settings().turnstile_secret_key, "response": token, "remoteip": ip})
        if r.status_code != 200:
            log.warning("Turnstile siteverify returned HTTP %s", r.status_code)
            return None
        return r.json()
    except Exception as exc:  # timeout, DNS, invalid JSON: no verification, no account
        log.warning("Turnstile verification error: %s", type(exc).__name__)
        return None


# Swappable in tests.
VERIFY = _verify_turnstile


def token_accepted(token: str | None, ip: str, action: str) -> bool:
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LENGTH:
        return False
    allowed = get_settings().turnstile_hostname_list
    if not allowed:
        log.error("Turnstile is enabled but no hostnames are allowed (set TURNSTILE_HOSTNAMES)")
        return False
    result = VERIFY(token, ip)
    if not result or result.get("success") is not True:
        if result and "invalid-input-secret" in (result.get("error-codes") or []):
            log.error("Turnstile rejected TURNSTILE_SECRET_KEY (invalid-input-secret): wrong or revoked secret")
        return False
    if result.get("action") != action:
        log.warning("Turnstile action mismatch: expected %s, got %s", action, result.get("action"))
        return False
    if (result.get("hostname") or "").lower() not in allowed:
        log.warning("Turnstile hostname %s is not allowed", result.get("hostname"))
        return False
    return True


def check(body: AntiSpam, request: Request, action: str) -> bool:
    """Return False for honeypot hits (caller responds vaguely); raise 400 on a failed challenge."""
    assert action in ACTIONS, action
    if body.website.strip():
        log.info("honeypot triggered from %s", client_ip(request))
        return False
    if get_settings().turnstile_secret_key:
        if not token_accepted(body.captcha_token, client_ip(request), action):
            raise HTTPException(400, "Please complete the verification challenge")
    return True
