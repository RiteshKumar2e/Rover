"""OAuth 2.0 sign-in with GitHub and Google (authorization code flow; PKCE for Google)."""
from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings


class OAuthError(Exception):
    pass


class OAuthUnverifiedEmail(OAuthError):
    """The provider account has no verified email, so Rover cannot safely sign it in."""


@dataclass
class Identity:
    provider: str
    provider_user_id: str
    email: str
    name: str


def callback_url(provider: str) -> str:
    s = get_settings()
    override = s.github_callback_url if provider == "github" else s.google_callback_url
    return override.rstrip("/") if override else f"{s.api_url}/api/auth/oauth/{provider}/callback"


def configured(provider: str) -> bool:
    s = get_settings()
    if provider == "github":
        return bool(s.github_client_id and s.github_client_secret)
    if provider == "google":
        return bool(s.google_client_id and s.google_client_secret)
    return False


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def authorize_url(provider: str, state: str, verifier: str) -> str:
    s = get_settings()
    if provider == "github":
        return "https://github.com/login/oauth/authorize?" + urlencode({
            "client_id": s.github_client_id, "redirect_uri": callback_url("github"), "scope": "read:user user:email",
            "state": state, "allow_signup": "true"})
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": s.google_client_id, "redirect_uri": callback_url("google"), "response_type": "code",
        "scope": "openid email profile", "state": state, "code_challenge": pkce_challenge(verifier),
        "code_challenge_method": "S256", "prompt": "select_account"})


def _github_identity(code: str, _verifier: str) -> Identity:
    s = get_settings()
    with httpx.Client(timeout=15, headers={"Accept": "application/json", "User-Agent": "rover-platform"}) as c:
        tok = c.post("https://github.com/login/oauth/access_token", data={
            "client_id": s.github_client_id, "client_secret": s.github_client_secret, "code": code,
            "redirect_uri": callback_url("github")}).json()
        access = tok.get("access_token")
        if not access:
            raise OAuthError(tok.get("error_description") or "GitHub did not return an access token")
        auth = {"Authorization": f"Bearer {access}"}
        user = c.get("https://api.github.com/user", headers=auth).json()
        emails = c.get("https://api.github.com/user/emails", headers=auth).json()
    primary = next((e for e in emails if isinstance(e, dict) and e.get("primary") and e.get("verified")), None)
    if not primary:
        raise OAuthUnverifiedEmail("Your GitHub account has no verified primary email")
    return Identity("github", str(user["id"]), primary["email"].lower(), user.get("name") or user.get("login") or "")


def _google_identity(code: str, verifier: str) -> Identity:
    s = get_settings()
    with httpx.Client(timeout=15) as c:
        tok = c.post("https://oauth2.googleapis.com/token", data={
            "client_id": s.google_client_id, "client_secret": s.google_client_secret, "code": code,
            "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": callback_url("google")}).json()
        access = tok.get("access_token")
        if not access:
            raise OAuthError(tok.get("error_description") or "Google did not return an access token")
        info = c.get("https://openidconnect.googleapis.com/v1/userinfo",
                     headers={"Authorization": f"Bearer {access}"}).json()
    if not info.get("email") or not info.get("email_verified"):
        raise OAuthUnverifiedEmail("Your Google account email is not verified")
    return Identity("google", str(info["sub"]), info["email"].lower(), info.get("name") or "")


# Swappable in tests.
EXCHANGE: dict[str, Callable[[str, str], Identity]] = {"github": _github_identity, "google": _google_identity}
