"""Operator-only infrastructure page and first-password setup for accounts created with Google/GitHub."""
from app.api.routes.auth import NO_PASSWORD
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import User
from tests.conftest import TEST_PASSWORD


def test_infrastructure_is_for_operators_only(user, monkeypatch):
    c = user["client"]
    assert c.get("/api/infrastructure").status_code == 403  # an ordinary signed-up user
    assert c.get("/api/auth/me").json()["user"]["is_admin"] is False
    monkeypatch.setattr(get_settings(), "platform_admins", "someone@else.com, ADA@example.com")
    assert c.get("/api/auth/me").json()["user"]["is_admin"] is True
    assert c.get("/api/infrastructure").status_code == 200


def test_admin_users_page_lists_accounts_without_secrets(user, jobs, monkeypatch):
    from app.models import AuditLog
    from tests.conftest import make_client, make_project, register, service_payload

    c = user["client"]
    p = make_project(c, user["org_id"])
    c.post("/api/services", json=service_payload(p["id"]))
    register(make_client(), email="bob@example.com", verify=False)

    assert c.get("/api/admin/users").status_code == 403  # an ordinary signed-up user
    monkeypatch.setattr(get_settings(), "platform_admins", "ada@example.com")
    r = c.get("/api/admin/users")
    assert r.status_code == 200
    data = r.json()
    by_email = {u["email"]: u for u in data["users"]}
    ada, bob = by_email["ada@example.com"], by_email["bob@example.com"]
    assert ada["is_admin"] and ada["email_verified"] and ada["sign_in_methods"] == ["password"]
    assert ada["projects"] == 1 and ada["services"] == 1 and ada["deployments"] == 1 and ada["plan"] == "Rover Free"
    assert ada["last_sign_in_at"] and ada["active_sessions"] >= 1
    assert not bob["email_verified"] and bob["services"] == 0 and not bob["is_admin"]
    assert data["summary"]["users"] == 2 and data["summary"]["verified"] == 1 and data["summary"]["new_last_7_days"] == 2
    text = r.text.lower()
    for secret in ("password_hash", "token", "ip_address", "$argon", "$2b$"):
        assert secret not in text
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="admin.users_viewed").count() == 1  # viewing is recorded
    assert make_client().get("/api/admin/users").status_code == 401


def test_oauth_account_sets_first_password_without_current(user):
    c = user["client"]
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="ada@example.com").one()
        u.password_hash = NO_PASSWORD
        db.commit()
    assert c.get("/api/auth/me").json()["user"]["has_password"] is False
    new = "Fresh-Start-2026!"
    r = c.post("/api/auth/change-password", json={"new_password": new})
    assert r.status_code == 204, r.text
    assert c.get("/api/auth/me").json()["user"]["has_password"] is True
    # From now on the current password is required again.
    again = c.post("/api/auth/change-password", json={"current_password": "", "new_password": "Another-One-2026!"})
    assert again.status_code == 400
    assert c.post("/api/auth/login", json={"email": "ada@example.com", "password": new}).status_code == 200


def test_password_account_still_needs_current_password(user):
    c = user["client"]
    assert c.post("/api/auth/change-password", json={"new_password": "Another-One-2026!"}).status_code == 400
    ok = c.post("/api/auth/change-password", json={"current_password": TEST_PASSWORD, "new_password": "Another-One-2026!"})
    assert ok.status_code == 204
