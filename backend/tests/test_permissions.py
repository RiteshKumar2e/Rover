from app.core.db import SessionLocal
from app.models import OrganizationMember, User
from tests.conftest import make_client, make_project, register, service_payload


def _second_user():
    c = make_client()
    me = register(c, email="eve@example.com")
    return c, me["organizations"][0]["id"]


def test_other_org_resources_are_invisible(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    eve, _ = _second_user()
    assert eve.get(f"/api/orgs/{user['org_id']}/projects").status_code == 404
    assert eve.get(f"/api/projects/{p['id']}").status_code == 404
    assert eve.get(f"/api/services/{svc['id']}").status_code == 404
    assert eve.get(f"/api/services/{svc['id']}/env").status_code == 404
    assert eve.get(f"/api/services/{svc['id']}/logs").status_code == 404
    assert eve.get(f"/api/deploys/{svc['deployment']['id']}").status_code == 404
    assert eve.post(f"/api/deploys/{svc['deployment']['id']}/cancel").status_code == 404
    assert eve.post("/api/services", json=service_payload(p["id"])).status_code == 404
    assert eve.get(f"/api/orgs/{user['org_id']}/usage").status_code == 404


def test_member_cannot_delete_project(user):
    c = user["client"]
    p = make_project(c, user["org_id"])
    eve, _ = _second_user()
    with SessionLocal() as db:
        eve_id = db.query(User).filter_by(email="eve@example.com").one().id
        db.add(OrganizationMember(organization_id=user["org_id"], user_id=eve_id, role="member"))
        db.commit()
    assert eve.get(f"/api/projects/{p['id']}").status_code == 200
    assert eve.delete(f"/api/projects/{p['id']}").status_code == 403


def test_admin_endpoints_require_admin(user):
    c = user["client"]
    assert c.put("/api/admin/plans/free/entitlements", json={"values": {"services": 5}}).status_code == 403
    with SessionLocal() as db:
        db.query(User).filter_by(email="ada@example.com").one().is_admin = True
        db.commit()
    r = c.put("/api/admin/plans/free/entitlements", json={"values": {"services": 5}})
    assert r.status_code == 200
    assert {e["key"]: e["value"] for e in r.json()["entitlements"]}["services"] == 5
    assert c.put("/api/admin/plans/free/entitlements", json={"values": {"bogus": 1}}).status_code == 422


def test_unauthenticated_requests_rejected(client):
    for path in ("/api/auth/me", "/api/notifications", "/api/orgs/x/projects"):
        assert client.get(path).status_code == 401
