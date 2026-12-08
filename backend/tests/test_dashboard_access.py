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


def _admin_and_bob(user, monkeypatch):
    from tests.conftest import make_client, make_project, register, service_payload

    monkeypatch.setattr(get_settings(), "platform_admins", "ada@example.com")
    bob_client = make_client()
    bob = register(bob_client, email="bob@example.com")
    p = make_project(bob_client, bob["organizations"][0]["id"], name="Bob app")
    svc = bob_client.post("/api/services", json=service_payload(p["id"], deploy_now=False)).json()
    return user["client"], bob_client, bob["user"]["id"], p, svc


def test_admin_suspends_and_restores_an_account(user, jobs, monkeypatch):
    from app.models import Project

    admin, bob_client, bob_id, project, svc = _admin_and_bob(user, monkeypatch)
    assert bob_client.post(f"/api/admin/users/{bob_id}/suspend", json={"reason": "spam"}).status_code == 403
    me_id = user["me"]["user"]["id"]
    assert admin.post(f"/api/admin/users/{me_id}/suspend", json={"reason": "test"}).status_code == 400  # not yourself

    r = admin.post(f"/api/admin/users/{bob_id}/suspend", json={"reason": "crypto mining"})
    assert r.status_code == 200, r.text
    assert r.json()["projects_suspended"] == 1
    assert bob_client.get("/api/auth/me").status_code == 401  # signed out everywhere
    login = make_login(bob_client)
    assert login.status_code == 403 and "suspended" in login.json()["detail"]
    with SessionLocal() as db:
        assert db.get(Project, project["id"]).lifecycle_status == "suspended"
    detail = admin.get(f"/api/admin/users/{bob_id}").json()
    assert detail["suspended"] and detail["suspended_reason"] == "crypto mining"
    assert [s["name"] for s in detail["services_list"]] == [svc["name"]]
    assert any(a["action"] == "admin.user_suspended" and a["by_admin"] for a in detail["activity"])
    assert admin.post(f"/api/admin/users/{bob_id}/suspend", json={"reason": "again"}).status_code == 409

    r = admin.post(f"/api/admin/users/{bob_id}/unsuspend")
    assert r.status_code == 200 and r.json()["projects_resumed"] == 1
    assert make_login(bob_client).status_code == 200
    with SessionLocal() as db:
        assert db.get(Project, project["id"]).lifecycle_status == "active"


def make_login(client):
    return client.post("/api/auth/login", json={"email": "bob@example.com", "password": TEST_PASSWORD})


def test_admin_signs_out_changes_plan_and_resends_verification(user, jobs, monkeypatch):
    from app.services import email as email_svc
    from tests.conftest import make_client, register

    admin, bob_client, bob_id, _, _ = _admin_and_bob(user, monkeypatch)
    r = admin.post(f"/api/admin/users/{bob_id}/sign-out")
    assert r.status_code == 200 and r.json()["sessions_ended"] >= 1
    assert bob_client.get("/api/auth/me").status_code == 401

    assert admin.put(f"/api/admin/users/{bob_id}/plan", json={"plan_slug": "nope"}).status_code == 404
    r = admin.put(f"/api/admin/users/{bob_id}/plan", json={"plan_slug": "pro"})
    assert r.status_code == 200 and r.json()["plan"] == "Rover Pro"
    assert admin.get(f"/api/admin/users/{bob_id}").json()["plan"] == "Rover Pro"

    assert admin.post(f"/api/admin/users/{bob_id}/resend-verification").status_code == 409  # bob is verified
    carol = register(make_client(), email="carol@example.com", verify=False)
    email_svc.OUTBOX.clear()
    assert admin.post(f"/api/admin/users/{carol['user']['id']}/resend-verification").status_code == 429  # just sent
    with SessionLocal() as db:
        from app.models import EmailToken
        db.query(EmailToken).delete()
        db.commit()
    assert admin.post(f"/api/admin/users/{carol['user']['id']}/resend-verification").status_code == 202
    assert email_svc.OUTBOX[-1]["To"] == "carol@example.com"


def test_admin_inbox_and_audit_log(user, monkeypatch):
    from app.models import ContactMessage

    c = user["client"]
    with SessionLocal() as db:
        db.add(ContactMessage(name="Eve", email="eve@example.com", topic="support", message="Deploy stuck",
                              ip_address="203.0.113.9"))
        db.commit()
    assert c.get("/api/admin/contact-messages").status_code == 403
    assert c.get("/api/admin/audit").status_code == 403
    monkeypatch.setattr(get_settings(), "platform_admins", "ada@example.com")
    inbox = c.get("/api/admin/contact-messages?status=new").json()
    assert inbox["counts"]["new"] == 1 and inbox["messages"][0]["message"] == "Deploy stuck"
    assert "203.0.113.9" not in c.get("/api/admin/contact-messages").text  # sender IPs are not shown
    msg_id = inbox["messages"][0]["id"]
    assert c.patch(f"/api/admin/contact-messages/{msg_id}", json={"status": "bogus"}).status_code == 422
    assert c.patch(f"/api/admin/contact-messages/{msg_id}", json={"status": "resolved"}).status_code == 200
    assert c.get("/api/admin/contact-messages?status=new").json()["messages"] == []

    entries = c.get("/api/admin/audit?action=contact").json()["entries"]
    assert entries[0]["action"] == "admin.contact_message_updated" and entries[0]["actor_email"] == "ada@example.com"
    assert c.get("/api/admin/audit?user=nobody").json()["entries"] == []
    assert all("ip" not in e["details"] for e in c.get("/api/admin/audit").json()["entries"])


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
