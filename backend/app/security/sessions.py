from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import User, UserSession
from app.models.base import utcnow
from app.security.crypto import hash_token, new_token
from app.security.ratelimit import client_ip

SESSION_COOKIE = "rover_session"


SUSPENDED_MESSAGE = "This account is suspended. Contact support if you think this is a mistake."


def create_session(db: Session, user: User, request: Request, response: Response) -> None:
    if user.suspended_at is not None:  # every sign-in path ends here
        raise HTTPException(status.HTTP_403_FORBIDDEN, SUSPENDED_MESSAGE)
    s = get_settings()
    token = new_token()
    db.add(UserSession(
        user_id=user.id, token_hash=hash_token(token), expires_at=utcnow() + timedelta(hours=s.session_ttl_hours),
        ip_address=client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:400],
    ))
    response.set_cookie(SESSION_COOKIE, token, max_age=s.session_ttl_hours * 3600, httponly=True,
                        secure=s.cookie_secure, samesite="lax", path="/")


def lookup_session(db: Session, token: str | None) -> UserSession | None:
    if not token:
        return None
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if sess is None or sess.revoked_at is not None:
        return None
    expires = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=utcnow().tzinfo)
    if expires <= utcnow():
        return None
    return sess


def lookup_session_user(db: Session, token: str | None) -> User | None:
    """The signed-in user for a session cookie, in ONE query (session joined to its user).
    Runs on every authenticated request; each Turso round trip is ~200 ms from the origin, so this saves
    one per request compared with lookup_session() followed by db.get(User)."""
    if not token:
        return None
    row = db.execute(select(UserSession, User).join(User, User.id == UserSession.user_id)
                     .where(UserSession.token_hash == hash_token(token))).first()
    if row is None:
        return None
    sess, user = row
    if sess.revoked_at is not None or user.deleted_at is not None or user.suspended_at is not None:
        return None
    expires = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=utcnow().tzinfo)
    if expires <= utcnow():
        return None
    return user


def revoke_session(db: Session, token: str | None, response: Response) -> None:
    sess = lookup_session(db, token)
    if sess:
        sess.revoked_at = utcnow()
    response.delete_cookie(SESSION_COOKIE, path="/")


def revoke_all_sessions(db: Session, user_id: str) -> None:
    now = utcnow()
    for sess in db.scalars(select(UserSession).where(UserSession.user_id == user_id,
                                                     UserSession.revoked_at.is_(None))):
        sess.revoked_at = now
