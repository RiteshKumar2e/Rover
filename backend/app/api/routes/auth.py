from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.models import EmailToken, OAuthAccount, Organization, OrganizationMember, User, UserSession
from app.models.base import new_id, utcnow
from app.schemas.auth import (
    ChangePasswordIn, EmailIn, LoginIn, MeOut, OrgOut, OtpIn, RegisterIn, ResetPasswordIn, SessionOut, TokenIn,
    UserOut,
)
from app.security import antispam
from app.security.crypto import (
    constant_time_equals, decrypt, encrypt, hash_password, hash_token, new_token, verify_password,
)
from app.security.ratelimit import client_ip, hit, limit_auth
from app.security.sessions import (
    SESSION_COOKIE, create_session, lookup_session, lookup_session_user, revoke_all_sessions, revoke_session,
)
from app.services.audit import audit
from app.services import oauth
from app.services import email_templates
from app.services.email import send_email
from app.services.quotas import ensure_billing_account

router = APIRouter(prefix="/api/auth", tags=["auth"])
log = logging.getLogger("rover.auth")

# A fixed hash so failed lookups take as long as real password checks (no user enumeration by timing).
_DUMMY_HASH: str | None = None


def _dummy_hash() -> str:
    """Computed on first use, not at import (hashing is deliberately slow and would delay start-up)."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("timing-equalizer-not-a-password")
    return _DUMMY_HASH


def user_out(u: User) -> UserOut:
    from app.api.deps import is_platform_admin

    return UserOut(id=u.id, email=u.email, name=u.name, email_verified=u.email_verified_at is not None,
                   is_admin=is_platform_admin(u), has_password=u.password_hash != NO_PASSWORD,
                   created_at=u.created_at)


def me_out(db: Session, u: User) -> MeOut:
    rows = db.execute(select(OrganizationMember, Organization).join(Organization).where(
        OrganizationMember.user_id == u.id, Organization.deleted_at.is_(None)).order_by(Organization.created_at)).all()
    orgs = [OrgOut(id=o.id, name=o.name, slug=o.slug, role=m.role, is_personal=o.is_personal) for m, o in rows]
    return MeOut(user=user_out(u), organizations=orgs)


def _issue_email_token(db: Session, user: User, purpose: str, ttl: timedelta) -> str:
    token = new_token()
    db.add(EmailToken(user_id=user.id, purpose=purpose, token_hash=hash_token(token), expires_at=utcnow() + ttl))
    return token


def _consume_email_token(db: Session, token: str, purpose: str) -> User:
    row = db.scalar(select(EmailToken).where(EmailToken.token_hash == hash_token(token), EmailToken.purpose == purpose))
    now = utcnow()
    expires = row.expires_at if row and row.expires_at.tzinfo else (row.expires_at.replace(tzinfo=now.tzinfo) if row else None)
    if row is None or row.used_at is not None or expires <= now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This link is invalid or has expired")
    row.used_at = now
    user = db.get(User, row.user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This link is invalid or has expired")
    return user


OTP_TTL = timedelta(minutes=10)
OTP_RESEND_AFTER = timedelta(seconds=60)
OTP_MAX_ATTEMPTS = 5  # wrong codes per user per 15 minutes; after that a new code is needed
# Password attempts per account per 15 minutes, from any number of IPs (the per-IP limit alone lets a
# botnet spread guesses for one account). Counted before the password check, so the right password
# guessed late is refused too; generous enough that a real user never meets it.
LOGIN_MAX_ATTEMPTS_PER_ACCOUNT = 20


def _otp_hash(user: User, code: str, purpose: str = "verify_otp") -> str:
    # Codes repeat across users and purposes; binding the hash to both keeps token_hash unique.
    return hash_token(f"{purpose}:{user.id}:{code}")


def _issue_otp(db: Session, user: User, purpose: str = "verify_otp") -> str:
    """A fresh 6-digit code (verify_otp: confirm the email; login_otp: second sign-in step).
    Any earlier unused code of the same purpose stops working."""
    now = utcnow()
    for old in db.scalars(select(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose,
                                                   EmailToken.used_at.is_(None))):
        old.used_at = now
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(EmailToken(user_id=user.id, purpose=purpose, token_hash=_otp_hash(user, code, purpose),
                      expires_at=now + OTP_TTL))
    return code


def _check_otp(db: Session, user: User, code: str, purpose: str) -> None:
    """Consume ``code`` or raise: rate-limited, single-use, expiring."""
    if not hit(f"{purpose}:{user.id}", OTP_MAX_ATTEMPTS, 900):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong codes. Request a new code and try again.")
    row = db.scalar(select(EmailToken).where(EmailToken.token_hash == _otp_hash(user, code, purpose),
                                             EmailToken.purpose == purpose, EmailToken.user_id == user.id))
    now = utcnow()
    if row is None or row.used_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code isn't right. Check the latest email and try again.")
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=now.tzinfo)
    if expires <= now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code has expired. Request a new one.")
    row.used_at = now


def _resend_wait(db: Session, user: User, purpose: str) -> int:
    """Seconds until another code may be sent (0 = now)."""
    last = db.scalar(select(EmailToken.created_at).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose)
                     .order_by(EmailToken.created_at.desc()).limit(1))
    if last is None:
        return 0
    last = last if last.tzinfo else last.replace(tzinfo=utcnow().tzinfo)
    return max(0, int((last + OTP_RESEND_AFTER - utcnow()).total_seconds()))


def _deliver(to: str, mail: email_templates.Email) -> None:
    send_email(to, mail.subject, mail.text, mail.html)


def _send_signin_code(user: User, code: str) -> None:
    _deliver(user.email, email_templates.signin_code(user.email, code, int(OTP_TTL.total_seconds() // 60)))


def _send_verification(db: Session, user: User) -> None:
    """One email with a 6-digit code (entered in the app's popup) and a link (works from any device)."""
    code = _issue_otp(db, user)
    token = _issue_email_token(db, user, "verify_email", timedelta(hours=48))
    link = f"{get_settings().app_url}/verify-email?token={token}"
    _deliver(user.email, email_templates.verify_email(user.email, code, int(OTP_TTL.total_seconds() // 60), link, 48))


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]
    return slug or "workspace"


class SignupNotAllowed(HTTPException):
    def __init__(self) -> None:
        super().__init__(status.HTTP_403_FORBIDDEN,
                         "Rover is in private beta. This email is not on the invite list; ask the operator for an invite.")


def _create_user(db: Session, email: str, password_hash: str, name: str, request: Request, *,
                 verified: bool = False, via: str = "password") -> User:
    """New user with a personal workspace on the default plan. Every sign-up path goes through here,
    so the private-beta invite list (SIGNUP_ALLOWLIST) is enforced in one place."""
    if not get_settings().signup_allowed(email):
        raise SignupNotAllowed()
    user = User(email=email, password_hash=password_hash, name=name.strip(),
                email_verified_at=utcnow() if verified else None)
    db.add(user)
    db.flush()
    base = name.strip() or email.split("@")[0]
    org = Organization(name=f"{base}'s workspace", slug=f"{_slugify(base)}-{new_id()[:6]}", is_personal=True)
    db.add(org)
    db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))
    ensure_billing_account(db, org.id)
    audit(db, "user.registered", org_id=org.id, actor_id=user.id, ip=client_ip(request), via=via)
    return user


@router.post("/register", response_model=MeOut, status_code=201, dependencies=[Depends(limit_auth)])
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not antispam.check(body, request, "signup"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Registration failed")
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = _create_user(db, email, hash_password(body.password), body.name, request)
    _send_verification(db, user)
    create_session(db, user, request, response)
    db.commit()
    return me_out(db, user)


@router.post("/login", response_model=MeOut, dependencies=[Depends(limit_auth)])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not hit(f"login:{body.email.lower()}", LOGIN_MAX_ATTEMPTS_PER_ACCOUNT, 900):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many sign-in attempts for this account. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.email == body.email.lower(), User.deleted_at.is_(None)))
    ok = verify_password(user.password_hash if user else _dummy_hash(), body.password)
    if not user or not ok:
        audit(db, "user.login_failed", ip=client_ip(request), email=body.email.lower())
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    create_session(db, user, request, response)
    audit(db, "user.login", actor_id=user.id, ip=client_ip(request))
    db.commit()
    return me_out(db, user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    revoke_session(db, request.cookies.get(SESSION_COOKIE), response)
    db.commit()
    response.status_code = 204
    return response


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return me_out(db, user)


@router.get("/session", response_model=SessionOut)
def session(request: Request, db: Session = Depends(get_db)):
    """Like /me, but answers 200 for signed-out visitors so the app can check quietly."""
    user = lookup_session_user(db, request.cookies.get(SESSION_COOKIE))  # one query, not two
    if user is None:
        return SessionOut(authenticated=False)
    return SessionOut(authenticated=True, me=me_out(db, user))


@router.post("/change-password", status_code=204, dependencies=[Depends(limit_auth)])
def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    first_password = user.password_hash == NO_PASSWORD
    if not first_password and not verify_password(user.password_hash, body.current_password):
        audit(db, "user.password_change_failed", actor_id=user.id, ip=client_ip(request))
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    if not first_password and verify_password(user.password_hash, body.new_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a password different from the current one")
    user.password_hash = hash_password(body.new_password)
    # Sign out every other device; keep this session.
    current = lookup_session(db, request.cookies.get(SESSION_COOKIE))
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
        if current is None or s.id != current.id:
            s.revoked_at = utcnow()
    audit(db, "user.password_set" if first_password else "user.password_changed", actor_id=user.id,
          ip=client_ip(request))
    db.commit()
    return Response(status_code=204)


@router.post("/verify-email", response_model=UserOut, dependencies=[Depends(limit_auth)])
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    user = _consume_email_token(db, body.token, "verify_email")
    user.email_verified_at = user.email_verified_at or utcnow()
    audit(db, "user.email_verified", actor_id=user.id)
    db.commit()
    return user_out(user)


@router.post("/resend-verification", status_code=202, dependencies=[Depends(limit_auth)])
def resend_verification(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.email_verified_at is None:
        wait = _resend_wait(db, user, "verify_otp")
        if wait:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, f"Please wait {wait}s before requesting a new code")
        _send_verification(db, user)
        db.commit()
    return {"status": "sent", "resend_after_seconds": int(OTP_RESEND_AFTER.total_seconds())}


@router.post("/verify-otp", response_model=MeOut, dependencies=[Depends(limit_auth)])
def verify_otp(body: OtpIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Verify the signed-in user's email with the 6-digit code from the verification email."""
    if user.email_verified_at is not None:
        return me_out(db, user)
    try:
        _check_otp(db, user, body.code, "verify_otp")
    except HTTPException:
        db.commit()  # keep nothing half-done; the attempt counter lives in the rate limiter
        raise
    user.email_verified_at = utcnow()
    audit(db, "user.email_verified", actor_id=user.id, via="otp")
    db.commit()
    return me_out(db, user)


# ---- second sign-in step for OAuth providers in OAUTH_EMAIL_CODE ---------------------------------
def _pending_user(request: Request, db: Session) -> tuple[User, dict]:
    raw = request.cookies.get(PENDING_COOKIE)
    try:
        data = json.loads(decrypt(raw)) if raw else None
    except ValueError:
        data = None
    if not data or utcnow().timestamp() - data.get("t", 0) > OTP_TTL.total_seconds():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This sign-in expired. Start again with Continue with Google.")
    user = db.get(User, data["u"])
    if user is None or user.deleted_at is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This sign-in expired. Start again with Continue with Google.")
    return user, data


@router.get("/signin-code")
def signin_code_status(request: Request, db: Session = Depends(get_db)):
    """Which address the pending sign-in's code went to (only for the browser holding the pending cookie)."""
    user, data = _pending_user(request, db)
    return {"email": user.email, "provider": data["p"]}


@router.post("/signin-code/verify", dependencies=[Depends(limit_auth)])
def signin_code_verify(body: OtpIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user, data = _pending_user(request, db)
    try:
        _check_otp(db, user, body.code, "login_otp")
    except HTTPException:
        db.commit()
        raise
    create_session(db, user, request, response)
    audit(db, "user.login", actor_id=user.id, ip=client_ip(request), via=data["p"], second_factor="email_code")
    db.commit()
    response.delete_cookie(PENDING_COOKIE, path="/api/auth")
    return {"me": me_out(db, user), "next": _safe_next(data.get("n"))}


@router.post("/signin-code/resend", status_code=202, dependencies=[Depends(limit_auth)])
def signin_code_resend(request: Request, db: Session = Depends(get_db)):
    user, _ = _pending_user(request, db)
    wait = _resend_wait(db, user, "login_otp")
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, f"Please wait {wait}s before requesting a new code")
    _send_signin_code(user, _issue_otp(db, user, "login_otp"))
    db.commit()
    return {"status": "sent", "resend_after_seconds": int(OTP_RESEND_AFTER.total_seconds())}


@router.post("/signin-code/cancel", status_code=204)
def signin_code_cancel():
    resp = Response(status_code=204)
    resp.delete_cookie(PENDING_COOKIE, path="/api/auth")
    return resp


@router.post("/forgot-password", status_code=202, dependencies=[Depends(limit_auth)])
def forgot_password(body: EmailIn, request: Request, db: Session = Depends(get_db)):
    if not antispam.check(body, request, "password_reset"):
        return {"status": "accepted"}  # same answer as a real request
    user = db.scalar(select(User).where(User.email == body.email.lower(), User.deleted_at.is_(None)))
    if user:  # same response either way: no account enumeration
        token = _issue_email_token(db, user, "reset_password", timedelta(hours=1))
        link = f"{get_settings().app_url}/reset-password?token={token}"
        _deliver(user.email, email_templates.reset_password(user.email, link, 1))
        db.commit()
    return {"status": "accepted"}


@router.post("/reset-password", status_code=204, dependencies=[Depends(limit_auth)])
def reset_password(body: ResetPasswordIn, db: Session = Depends(get_db)):
    user = _consume_email_token(db, body.token, "reset_password")
    user.password_hash = hash_password(body.password)
    revoke_all_sessions(db, user.id)
    audit(db, "user.password_reset", actor_id=user.id)
    db.commit()
    return Response(status_code=204)


@router.get("/providers")
async def providers():  # settings only, no I/O: runs on the event loop instead of taking a worker thread
    """Which sign-in methods are available, for the login page."""
    s = get_settings()
    return {"turnstile": bool(s.turnstile_secret_key),
            "oauth": {p: oauth.configured(p) for p in OAUTH_PROVIDERS}}


# ---- OAuth sign-in (GitHub, Google) -------------------------------------------------------------
OAUTH_PROVIDERS = ("github", "google")
OAUTH_COOKIE = "rover_oauth"
# Sign-ins through these providers also need the 6-digit code emailed to the account, every time.
OAUTH_EMAIL_CODE = {"google"}
# Encrypted, short-lived "provider said yes, waiting for the email code" marker (no session yet).
PENDING_COOKIE = "rover_signin_pending"
# Users created by OAuth have no password until they set one with "forgot password".
NO_PASSWORD = "!oauth-no-password"


def _login_redirect(error: str) -> RedirectResponse:
    return RedirectResponse(f"{get_settings().app_url}/login?error={error}", status_code=303)


def _safe_next(next_path: str | None) -> str:
    return next_path if next_path and next_path.startswith("/") and not next_path.startswith("//") else "/dashboard"


@router.get("/oauth/{provider}/start")
def oauth_start(provider: str, next: str | None = None):
    if provider not in OAUTH_PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    if not oauth.configured(provider):
        return _login_redirect("oauth_not_configured")
    state, verifier = new_token(24), new_token(48)
    resp = RedirectResponse(oauth.authorize_url(provider, state, verifier), status_code=302)
    # Bound to this browser; checked on callback (CSRF protection for the OAuth flow).
    payload = json.dumps({"p": provider, "s": state, "v": verifier, "n": _safe_next(next)})
    resp.set_cookie(OAUTH_COOKIE, encrypt(payload), max_age=600, httponly=True, secure=get_settings().cookie_secure,
                    samesite="lax", path="/api/auth/oauth")
    return resp


@router.get("/oauth/{provider}/callback")
def oauth_callback(provider: str, request: Request, code: str | None = None, state: str | None = None,
                   error: str | None = None, db: Session = Depends(get_db)):
    raw = request.cookies.get(OAUTH_COOKIE)
    try:
        saved = json.loads(decrypt(raw)) if raw else None
    except ValueError:
        saved = None
    if error:
        resp = _login_redirect("oauth_cancelled")
    elif not saved or saved["p"] != provider or not state or not constant_time_equals(saved["s"], state) or not code:
        resp = _login_redirect("oauth_state")
    else:
        try:
            ident = oauth.EXCHANGE[provider](code, saved["v"])
        except oauth.OAuthUnverifiedEmail as exc:
            log.info("oauth %s refused: %s", provider, exc)
            resp = _login_redirect("oauth_unverified")
        except (oauth.OAuthError, httpx.HTTPError, KeyError, ValueError) as exc:
            # Provider/config problems (e.g. a wrong client secret) land here, not on the user.
            log.warning("oauth %s failed: %s", provider, exc)
            resp = _login_redirect("oauth_failed")
        else:
            try:
                user = _oauth_user(db, ident, request)
            except SignupNotAllowed:
                db.rollback()
                return _login_redirect("not_invited")
            if user.suspended_at is not None:
                db.rollback()
                resp = _login_redirect("suspended")
            elif provider in OAUTH_EMAIL_CODE:
                # Second step: no session yet. Email a code; the sign-in page asks for it.
                db.commit()  # keep the (new) account and provider link
                code = _issue_otp(db, user, "login_otp")
                _send_signin_code(user, code)
                audit(db, "user.login_code_sent", actor_id=user.id, ip=client_ip(request), via=provider)
                db.commit()
                resp = RedirectResponse(f"{get_settings().app_url}/login?signin=code", status_code=303)
                pending = json.dumps({"u": user.id, "p": provider, "n": saved["n"],
                                      "t": int(utcnow().timestamp())})
                resp.set_cookie(PENDING_COOKIE, encrypt(pending), max_age=int(OTP_TTL.total_seconds()), httponly=True,
                                secure=get_settings().cookie_secure, samesite="lax", path="/api/auth")
            else:
                resp = RedirectResponse(f"{get_settings().app_url}{saved['n']}", status_code=303)
                create_session(db, user, request, resp)
                audit(db, "user.login", actor_id=user.id, ip=client_ip(request), via=provider)
                db.commit()
    resp.delete_cookie(OAUTH_COOKIE, path="/api/auth/oauth")
    return resp


def _oauth_user(db: Session, ident: oauth.Identity, request: Request) -> User:
    link = db.scalar(select(OAuthAccount).where(OAuthAccount.provider == ident.provider,
                                                OAuthAccount.provider_user_id == ident.provider_user_id))
    if link:
        user = db.get(User, link.user_id)
        if user and user.deleted_at is None:
            return user
    # The provider verified this email, so it is safe to attach to an existing account with it.
    user = db.scalar(select(User).where(User.email == ident.email, User.deleted_at.is_(None)))
    if user is None:
        user = _create_user(db, ident.email, NO_PASSWORD, ident.name, request, verified=True, via=ident.provider)
    elif user.email_verified_at is None:
        user.email_verified_at = utcnow()
    db.add(OAuthAccount(user_id=user.id, provider=ident.provider, provider_user_id=ident.provider_user_id,
                        email=ident.email))
    db.flush()
    return user
