from datetime import timedelta

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import User
from tests.conftest import TEST_PASSWORD, latest_token, make_client, register


def test_register_creates_personal_org_and_session(client):
    me = register(client, verify=False)
    assert me["user"]["email"] == "ada@example.com"
    assert me["user"]["email_verified"] is False
    assert me["organizations"][0]["role"] == "owner"
    assert client.get("/api/auth/me").status_code == 200
    with SessionLocal() as db:
        u = db.scalar(select(User))
        assert u.password_hash.startswith("$argon2")  # never plaintext
        assert TEST_PASSWORD not in u.password_hash


def test_duplicate_email_rejected(client):
    register(client)
    r = make_client().post("/api/auth/register", json={"email": "ADA@example.com", "password": "another-pass-1"})
    assert r.status_code == 409


def test_weak_password_rejected(client):
    r = client.post("/api/auth/register", json={"email": "x@example.com", "password": "1234567890"})
    assert r.status_code == 422


def test_login_logout_flow(client):
    register(client)
    c = make_client()
    assert c.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "ada@example.com", "password": TEST_PASSWORD}).status_code == 200
    assert c.get("/api/auth/me").status_code == 200
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_session_cookie_is_httponly(client):
    r = client.post("/api/auth/register", json={"email": "c@example.com", "password": TEST_PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_csrf_header_required_for_mutations(client):
    register(client)
    bare = client.post("/api/auth/logout", headers={"X-Rover-Client": ""})
    assert bare.status_code == 403


def test_email_verification(client):
    register(client, verify=False)
    token = latest_token("verify-email")
    assert client.post("/api/auth/verify-email", json={"token": token}).json()["email_verified"] is True
    # single use
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_password_reset_revokes_sessions(client):
    register(client)
    other = make_client()
    other.post("/api/auth/login", json={"email": "ada@example.com", "password": TEST_PASSWORD})
    assert client.post("/api/auth/forgot-password", json={"email": "ada@example.com"}).status_code == 202
    token = latest_token("reset-password")
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "new-password-42"}).status_code == 204
    assert other.get("/api/auth/me").status_code == 401
    fresh = make_client()
    assert fresh.post("/api/auth/login", json={"email": "ada@example.com", "password": "new-password-42"}).status_code == 200


def test_forgot_password_does_not_reveal_accounts(client):
    r = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert r.status_code == 202


def test_auth_rate_limit(client):
    codes = [client.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}).status_code
             for _ in range(12)]
    assert 429 in codes


def test_honeypot_blocks_bot_signups(client):
    r = client.post("/api/auth/register", json={"email": "bot@example.com", "password": TEST_PASSWORD,
                                                "website": "http://spam.example"})
    assert r.status_code == 400
    assert client.post("/api/auth/login", json={"email": "bot@example.com", "password": TEST_PASSWORD}).status_code == 401


def test_turnstile_required_when_configured(client, monkeypatch):
    from app.core.config import get_settings
    from app.security import antispam
    monkeypatch.setattr(get_settings(), "turnstile_secret_key", "secret")
    monkeypatch.setattr(get_settings(), "turnstile_hostnames", "rover.riteshkr.xyz")
    # Siteverify results by token: only the right action on the right host is accepted.
    results = {
        "good": {"success": True, "action": "signup", "hostname": "rover.riteshkr.xyz"},
        "bad": {"success": False, "error-codes": ["invalid-input-response"]},
        "wrong-action": {"success": True, "action": "contact", "hostname": "rover.riteshkr.xyz"},
        "wrong-host": {"success": True, "action": "signup", "hostname": "evil.example"},
        "reset": {"success": True, "action": "password_reset", "hostname": "rover.riteshkr.xyz"},
    }
    seen = []
    monkeypatch.setattr(antispam, "VERIFY", lambda token, ip: seen.append(token) or results.get(token))
    body = {"email": "h@example.com", "password": TEST_PASSWORD}
    assert client.post("/api/auth/register", json=body).status_code == 400
    for token in ("bad", "wrong-action", "wrong-host", "unreachable"):
        assert client.post("/api/auth/register", json={**body, "captcha_token": token}).status_code == 400, token
    too_long = "x" * 2049
    assert client.post("/api/auth/register", json={**body, "captcha_token": too_long}).status_code in (400, 422)
    assert too_long not in seen  # never sent to Cloudflare
    assert client.post("/api/auth/register", json={**body, "captcha_token": "good"}).status_code == 201
    # The password-reset form has its own action.
    assert client.post("/api/auth/forgot-password", json={"email": "h@example.com", "captcha_token": "good"}).status_code == 400
    assert client.post("/api/auth/forgot-password", json={"email": "h@example.com", "captcha_token": "reset"}).status_code == 202


def test_turnstile_hostnames_default_to_app_hosts(monkeypatch):
    from app.core.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "turnstile_hostnames", "")
    monkeypatch.setattr(s, "app_url", "https://rover.riteshkr.xyz")
    monkeypatch.setattr(s, "cors_origins", "https://rover.riteshkr.xyz,https://app.riteshkr.xyz")
    assert s.turnstile_hostname_list == ["app.riteshkr.xyz", "rover.riteshkr.xyz"]


def test_https_enforcement(monkeypatch):
    from app.core.config import get_settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    monkeypatch.setattr(get_settings(), "enforce_https", True)
    c = TestClient(create_app(), headers={"X-Rover-Client": "web"})
    r = c.get("/api/plans", headers={"x-forwarded-proto": "http"}, follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"].startswith("https://")
    ok = c.get("/api/plans", headers={"x-forwarded-proto": "https"})
    assert ok.status_code == 200 and "max-age" in ok.headers["strict-transport-security"]


def test_session_endpoint_is_quiet_when_signed_out(client):
    r = client.get("/api/auth/session")
    assert r.status_code == 200 and r.json() == {"authenticated": False, "me": None}
    register(client)
    r = client.get("/api/auth/session").json()
    assert r["authenticated"] is True and r["me"]["user"]["email"] == "ada@example.com"


def test_reset_uses_same_password_policy(client):
    register(client)
    client.post("/api/auth/forgot-password", json={"email": "ada@example.com"})
    token = latest_token("reset-password")
    for weak in ("1234567890", "abcdefghij", "aaaaaaaaa1", " padded-pass-1 "):
        assert client.post("/api/auth/reset-password", json={"token": token, "password": weak}).status_code == 422, weak


def test_change_password(client):
    register(client)
    other = make_client()
    other.post("/api/auth/login", json={"email": "ada@example.com", "password": TEST_PASSWORD})
    bad = client.post("/api/auth/change-password", json={"current_password": "nope", "new_password": "new-password-42"})
    assert bad.status_code == 400
    same = client.post("/api/auth/change-password", json={"current_password": TEST_PASSWORD,
                                                         "new_password": TEST_PASSWORD})
    assert same.status_code == 400
    ok = client.post("/api/auth/change-password", json={"current_password": TEST_PASSWORD,
                                                       "new_password": "new-password-42"})
    assert ok.status_code == 204
    assert client.get("/api/auth/me").status_code == 200      # this session kept
    assert other.get("/api/auth/me").status_code == 401       # other devices signed out


def test_api_timestamps_are_timezone_aware(client):
    """SQLite drops tzinfo; the API must still emit UTC offsets so browsers don't shift times."""
    me = register(client)
    assert me["user"]["created_at"].endswith(("+00:00", "Z"))
    activity = client.get(f"/api/orgs/{me['organizations'][0]['id']}/overview").json()["recent_activity"]
    assert all(a["created_at"].endswith(("+00:00", "Z")) for a in activity)


def _latest_code() -> str:
    from app.services import email as email_svc
    return email_svc.OUTBOX[-1]["Subject"].split()[0]


def test_email_otp_verifies_signed_in_user(client):
    register(client, verify=False)
    code = _latest_code()
    assert len(code) == 6 and code.isdigit()
    assert client.get("/api/auth/me").json()["user"]["email_verified"] is False
    wrong = "000000" if code != "000000" else "111111"
    r = client.post("/api/auth/verify-otp", json={"code": wrong})
    assert r.status_code == 400 and "isn't right" in r.json()["detail"]
    assert client.post("/api/auth/verify-otp", json={"code": "12ab56"}).status_code == 422
    r = client.post("/api/auth/verify-otp", json={"code": code})
    assert r.status_code == 200 and r.json()["user"]["email_verified"] is True
    assert client.post("/api/auth/verify-otp", json={"code": code}).status_code == 200  # already verified: no-op


def test_email_otp_resend_cooldown_and_old_code_invalidated(client, monkeypatch):
    from datetime import timedelta
    from app.api.routes import auth as auth_routes
    register(client, verify=False)
    first = _latest_code()
    r = client.post("/api/auth/resend-verification")
    assert r.status_code == 429 and "wait" in r.json()["detail"]
    monkeypatch.setattr(auth_routes, "OTP_RESEND_AFTER", timedelta(seconds=0))
    assert client.post("/api/auth/resend-verification").status_code == 202
    second = _latest_code()
    if second != first:
        assert client.post("/api/auth/verify-otp", json={"code": first}).status_code == 400
    assert client.post("/api/auth/verify-otp", json={"code": second}).status_code == 200


def test_email_otp_expires_and_limits_attempts(client):
    from app.models import EmailToken
    register(client, verify=False)
    code = _latest_code()
    with SessionLocal() as db:
        row = db.query(EmailToken).filter_by(purpose="verify_otp").one()
        row.expires_at = row.expires_at - timedelta(minutes=11)
        db.commit()
    assert "expired" in client.post("/api/auth/verify-otp", json={"code": code}).json()["detail"]
    for _ in range(4):
        client.post("/api/auth/verify-otp", json={"code": "999999" if code != "999999" else "888888"})
    r = client.post("/api/auth/verify-otp", json={"code": code})
    assert r.status_code == 429


def test_otp_requires_sign_in(client):
    assert client.post("/api/auth/verify-otp", json={"code": "123456"}).status_code == 401
