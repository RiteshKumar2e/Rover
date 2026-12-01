import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Deployment, DeploymentEvent
from app.services import state_machine as sm
from tests.conftest import make_project, service_payload


def _deployment(user, jobs) -> str:
    c = user["client"]
    p = make_project(c, user["org_id"])
    return c.post("/api/services", json=service_payload(p["id"])).json()["deployment"]["id"]


def test_happy_path_records_events(user, jobs):
    dep_id = _deployment(user, jobs)
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        for target in (sm.PREPARING, sm.BUILDING, sm.DEPLOYING, sm.LIVE):
            sm.transition(db, dep, target)
        db.commit()
        assert dep.started_at and dep.completed_at
        assert dep.build_status == "succeeded"
        events = db.scalars(select(DeploymentEvent).where(DeploymentEvent.deployment_id == dep_id)
                            .order_by(DeploymentEvent.created_at)).all()
        assert [e.to_status for e in events] == ["queued", "preparing", "building", "deploying", "live"]


@pytest.mark.parametrize("current,target", [
    ("queued", "live"), ("building", "queued"), ("live", "failed"), ("failed", "queued"),
    ("cancelled", "building"), ("superseded", "live"),
])
def test_invalid_transitions(current, target):
    assert not sm.can_transition(current, target)


def test_terminal_states_have_no_exits():
    for status in sm.TERMINAL:
        assert sm.TRANSITIONS[status] == frozenset()


def test_transition_raises(user, jobs):
    dep_id = _deployment(user, jobs)
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        with pytest.raises(sm.InvalidTransition):
            sm.transition(db, dep, sm.LIVE)


def test_build_failure_sets_build_status(user, jobs):
    dep_id = _deployment(user, jobs)
    with SessionLocal() as db:
        dep = db.get(Deployment, dep_id)
        sm.transition(db, dep, sm.PREPARING)
        sm.transition(db, dep, sm.BUILDING)
        sm.transition(db, dep, sm.FAILED, "npm ERR! missing script: build")
        db.commit()
        assert dep.build_status == "failed"
        assert dep.error_message.startswith("npm ERR!")


def test_newer_deploy_supersedes_queued(user, jobs):
    c = user["client"]
    p = make_project(c, user["org_id"])
    svc = c.post("/api/services", json=service_payload(p["id"])).json()
    first = svc["deployment"]["id"]
    second = c.post(f"/api/services/{svc['id']}/deploys", json={}).json()["id"]
    assert c.get(f"/api/deploys/{first}").json()["status"] == "superseded"
    assert c.get(f"/api/deploys/{second}").json()["status"] == "queued"
