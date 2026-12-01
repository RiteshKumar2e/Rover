from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Deployment, Region, User
from app.services import regions
from app.services import state_machine as sm
from app.workers import pipeline
from tests.conftest import make_project, service_payload


def _admin(user):
    with SessionLocal() as db:
        db.query(User).filter_by(email="ada@example.com").one().is_admin = True
        db.commit()


def test_catalog_is_india_first_and_honest(user, local_worker_online):
    data = user["client"].get("/api/regions").json()
    groups = [r["group"] for r in data["regions"]]
    assert groups[0] == "India" and {r["id"] for r in data["regions"] if r["group"] == "India"} == {
        "centralindia", "westindia", "southindia", "indiasouthcentral"}
    pune = next(r for r in data["regions"] if r["id"] == "centralindia")
    assert pune["city"] == "Pune" and pune["recommended"] and pune["provider_region_id"] == "centralindia"
    # No worker in India yet: not deployable, with a reason; default falls back to a live region.
    assert pune["available"] is False and "No Rover worker" in pune["unavailable_reason"]
    assert data["default_region"] == "local"
    local_worker_online.add("centralindia")
    assert user["client"].get("/api/regions").json()["default_region"] == "centralindia"


def test_default_prefers_country_and_none_when_nothing_live(user, local_worker_online):
    local_worker_online.update({"southeastasia", "westindia"})
    assert user["client"].get("/api/regions?country=SG").json()["default_region"] == "southeastasia"
    assert user["client"].get("/api/regions").json()["default_region"] == "westindia"  # India first
    local_worker_online.clear()
    assert user["client"].get("/api/regions").json()["default_region"] is None


def test_deploy_refused_when_region_has_no_worker(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    r = c.post("/api/services", json=service_payload(p["id"], region="centralindia"))
    assert r.status_code == 409 and "No Rover worker is online in Central India" in r.json()["detail"]
    assert jobs == []  # nothing sent anywhere
    # Creating without deploying is allowed for an enabled region; deploying later is still refused.
    svc = c.post("/api/services", json=service_payload(p["id"], region="centralindia", deploy_now=False)).json()
    assert svc["region"] == "centralindia"
    assert c.post(f"/api/services/{svc['id']}/deploys", json={}).status_code == 409


def test_selected_region_reaches_queue_and_deployment(user, jobs, local_worker_online):
    local_worker_online.add("westindia")
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"], region="westindia")).json()
    assert svc["region"] == "westindia" and svc["deployment"]["region"] == "westindia"
    assert jobs[-1][1]["region"] == "westindia"
    redeploy = c.post(f"/api/deploys/{svc['deployment']['id']}/redeploy").json()
    assert redeploy["region"] == "westindia" and jobs[-1][1]["region"] == "westindia"


def test_unknown_and_disabled_regions(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    assert c.post("/api/services", json=service_payload(p["id"], region="mars-1")).status_code == 422
    with SessionLocal() as db:
        regions.seed_regions(db)
        db.get(Region, "local").enabled = False
        db.commit()
    r = c.post("/api/services", json=service_payload(p["id"], region="local"))
    assert r.status_code == 409 and "not enabled" in r.json()["detail"]


def test_region_cannot_be_changed_by_patch(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"], deploy_now=False)).json()
    c.patch(f"/api/services/{svc['id']}", json={"region": "westindia", "name": "renamed"})
    assert c.get(f"/api/services/{svc['id']}").json()["region"] == "local"


def test_worker_refuses_job_for_other_region(user, jobs, monkeypatch):
    local_worker_online = regions.ONLINE()
    c = user["client"]
    p = make_project(c, user["org_id"])
    dep_id = c.post("/api/services", json=service_payload(p["id"])).json()["deployment"]["id"]
    monkeypatch.setattr(get_settings(), "region", "centralindia")  # this worker serves Pune only
    assert pipeline.build_and_deploy(dep_id) == "failed"
    with SessionLocal() as db:
        d = db.get(Deployment, dep_id)
        assert d.status == sm.FAILED and "refused a job for region local" in d.error_message
    assert "local" in local_worker_online


def test_admin_region_controls(user):
    c = user["client"]
    assert c.get("/api/admin/regions").status_code == 403
    _admin(user)
    r = c.patch("/api/admin/regions/westindia", json={"recommended": True, "is_default": True, "provider_region_id": "westindia"})
    assert r.status_code == 200 and r.json()["recommended"] and r.json()["is_default"]
    rows = {x["id"]: x for x in c.get("/api/admin/regions").json()["regions"]}
    assert rows["centralindia"]["recommended"] is False and rows["centralindia"]["is_default"] is False
    assert c.patch("/api/admin/regions/nowhere", json={"enabled": True}).status_code == 404


def test_existing_service_keeps_region_after_catalog_changes(user, jobs, local_worker_online):
    local_worker_online.add("southindia")
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"], region="southindia")).json()
    _admin(user)
    c.patch("/api/admin/regions/centralindia", json={"is_default": True})
    assert c.get(f"/api/services/{svc['id']}").json()["region"] == "southindia"
