from urllib.parse import parse_qs, urlparse

import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import OAuthAccount, User
from app.services import oauth
from tests.conftest import make_client, register


@pytest.fixture
def providers(monkeypatch):
    s = get_settings()
    for k in ("github_client_id", "github_client_secret", "google_client_id", "google_client_secret"):
        monkeypatch.setattr(s, k, "x")
    ident = {"value": oauth.Identity("github", "101", "octo@example.com", "Octo")}
    monkeypatch.setattr(oauth, "EXCHANGE", {"github": lambda code, v: ident["value"], "google": lambda code, v: ident["value"]})
    return ident


def _start(client, provider="github", nxt="/dashboard/services"):
    r = client.get(f"/api/auth/oauth/{provider}/start", params={"next": nxt}, follow_redirects=False)
    assert r.status_code == 302
    return parse_qs(urlparse(r.headers["location"]).query)


def test_providers_endpoint_reports_configuration(client, providers):
    assert client.get("/api/auth/providers").json()["oauth"] == {"github": True, "google": True}


def test_unconfigured_provider_redirects_with_error(client):
    r = client.get("/api/auth/oauth/google/start", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/login?error=oauth_not_configured")


def test_google_uses_pkce(client, providers):
    q = _start(client, "google")
    assert q["code_challenge_method"] == ["S256"] and q["code_challenge"][0] and q["state"][0]


def test_state_mismatch_is_rejected(client, providers):
    _start(client)
    r = client.get("/api/auth/oauth/github/callback", params={"code": "c", "state": "forged"}, follow_redirects=False)
    assert r.headers["location"].endswith("error=oauth_state")
    fresh = make_client()  # no state cookie at all
    r = fresh.get("/api/auth/oauth/github/callback", params={"code": "c", "state": "x"}, follow_redirects=False)
    assert r.headers["location"].endswith("error=oauth_state")


def test_new_identity_creates_verified_user_and_session(client, providers):
    q = _start(client)
    r = client.get("/api/auth/oauth/github/callback", params={"code": "c", "state": q["state"][0]}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/dashboard/services")
    me = client.get("/api/auth/me").json()
    assert me["user"]["email"] == "octo@example.com" and me["user"]["email_verified"] is True
    assert me["organizations"][0]["role"] == "owner"
    # Returning sign-in maps to the same user, no duplicate.
    other = make_client()
    q = _start(other)
    other.get("/api/auth/oauth/github/callback", params={"code": "c", "state": q["state"][0]}, follow_redirects=False)
    with SessionLocal() as db:
        assert db.query(User).count() == 1 and db.query(OAuthAccount).count() == 1


def test_verified_email_links_existing_account(client, providers):
    register(client, email="octo@example.com")
    providers["value"] = oauth.Identity("google", "g-7", "octo@example.com", "Octo")
    c = make_client()
    q = _start(c, "google")
    c.get("/api/auth/oauth/google/callback", params={"code": "c", "state": q["state"][0]}, follow_redirects=False)
    assert c.post("/api/auth/signin-code/verify", json={"code": _code()}).status_code == 200
    assert c.get("/api/auth/me").json()["user"]["email"] == "octo@example.com"
    with SessionLocal() as db:
        assert db.query(User).count() == 1
        assert db.query(OAuthAccount).one().provider == "google"


def test_provider_error_and_unsafe_next(client, providers):
    q = _start(client, nxt="//evil.example")
    r = client.get("/api/auth/oauth/github/callback", params={"code": "c", "state": q["state"][0]}, follow_redirects=False)
    assert r.headers["location"].endswith("/dashboard")  # open redirect blocked
    r = make_client().get("/api/auth/oauth/github/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert r.headers["location"].endswith("error=oauth_cancelled")


def test_callback_url_override(monkeypatch):
    s = get_settings()
    assert oauth.callback_url("github") == f"{s.api_url}/api/auth/oauth/github/callback"
    monkeypatch.setattr(s, "github_callback_url", "https://rover.example.com/api/auth/oauth/github/callback/")
    assert oauth.callback_url("github") == "https://rover.example.com/api/auth/oauth/github/callback"


def _code() -> str:
    from tests.conftest import latest_code
    return latest_code()


def _google_callback(c, nxt="/dashboard/services"):
    q = _start(c, "google", nxt)
    return c.get("/api/auth/oauth/google/callback", params={"code": "c", "state": q["state"][0]},
                 follow_redirects=False)


def test_google_sign_in_needs_the_emailed_code_every_time(client, providers):
    providers["value"] = oauth.Identity("google", "g-1", "octo@example.com", "Octo")
    for attempt in range(2):  # first sign-up and a returning sign-in both need a code
        c = make_client()
        r = _google_callback(c)
        assert r.status_code == 303 and r.headers["location"].endswith("/login?signin=code")
        assert c.get("/api/auth/me").status_code == 401  # no session yet
        assert c.get("/api/auth/signin-code").json() == {"email": "octo@example.com", "provider": "google"}
        code = _code()
        from app.services import email as email_svc
        msg = email_svc.OUTBOX[-1]
        assert msg["Subject"] == "Your Rover sign-in code" and code not in msg["Subject"]  # never in the subject
        assert code in msg.get_body(preferencelist=("html",)).get_content()
        wrong = "000000" if code != "000000" else "111111"
        assert c.post("/api/auth/signin-code/verify", json={"code": wrong}).status_code == 400
        assert c.get("/api/auth/me").status_code == 401
        r = c.post("/api/auth/signin-code/verify", json={"code": code})
        assert r.status_code == 200 and r.json()["next"] == "/dashboard/services"
        assert r.json()["me"]["user"]["email_verified"] is True
        assert c.get("/api/auth/me").json()["user"]["email"] == "octo@example.com"
        # The code is single-use and the pending sign-in is gone.
        assert c.post("/api/auth/signin-code/verify", json={"code": code}).status_code == 401
    with SessionLocal() as db:
        assert db.query(User).count() == 1


def test_signin_code_is_bound_to_the_browser_and_expires(client, providers, monkeypatch):
    providers["value"] = oauth.Identity("google", "g-2", "octo@example.com", "Octo")
    c = make_client()
    _google_callback(c)
    code = _code()
    # Another browser with the right code but no pending cookie gets nothing.
    assert make_client().post("/api/auth/signin-code/verify", json={"code": code}).status_code == 401
    from app.api.routes import auth as auth_routes
    from datetime import timedelta
    monkeypatch.setattr(auth_routes, "OTP_TTL", timedelta(seconds=-1))
    r = c.post("/api/auth/signin-code/verify", json={"code": code})
    assert r.status_code == 401 and "expired" in r.json()["detail"]


def test_signin_code_resend_and_cancel(client, providers, monkeypatch):
    providers["value"] = oauth.Identity("google", "g-3", "octo@example.com", "Octo")
    c = make_client()
    _google_callback(c)
    first = _code()
    assert c.post("/api/auth/signin-code/resend").status_code == 429  # just sent
    from app.api.routes import auth as auth_routes
    from datetime import timedelta
    monkeypatch.setattr(auth_routes, "OTP_RESEND_AFTER", timedelta(seconds=0))
    assert c.post("/api/auth/signin-code/resend").status_code == 202
    second = _code()
    if second != first:
        assert c.post("/api/auth/signin-code/verify", json={"code": first}).status_code == 400
    assert c.post("/api/auth/signin-code/cancel").status_code == 204
    assert c.post("/api/auth/signin-code/verify", json={"code": second}).status_code == 401


def test_github_sign_in_is_unchanged(client, providers):
    q = _start(client)
    r = client.get("/api/auth/oauth/github/callback", params={"code": "c", "state": q["state"][0]}, follow_redirects=False)
    assert r.headers["location"].endswith("/dashboard/services")
    assert client.get("/api/auth/me").status_code == 200
