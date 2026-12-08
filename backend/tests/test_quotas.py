from datetime import datetime, timezone

import pytest

from app.core.db import SessionLocal
from app.models import Plan, UsageRecord
from app.services import quotas
from tests.conftest import make_project, service_payload


def test_month_period_boundaries():
    start, end = quotas.month_period(datetime(2026, 2, 14, 9, tzinfo=timezone.utc))
    assert start == datetime(2026, 2, 1, tzinfo=timezone.utc)
    assert end == datetime(2026, 3, 1, tzinfo=timezone.utc)


def test_free_plan_seed_matches_proposal():
    with SessionLocal() as db:
        plan = db.query(Plan).filter_by(slug="free").one()
        ent = quotas.entitlements(db, plan.id)
    assert ent["instance_hours"] == 2000 and ent["bandwidth_gb"] == 10 and ent["services"] == 25
    assert ent["custom_domains"] == 3 and ent["ram_mb_per_instance"] == 750
    assert ent["cpu_millicores_per_instance"] == 1000 and ent["build_minutes"] == 500
    # 2,000 shared hours over a 30-day month is ~2.78 always-on instances, account-wide.
    assert ent["instance_hours"] / (30 * 24) == pytest.approx(2.78, abs=0.01)


def test_seed_does_not_overwrite_admin_values():
    with SessionLocal() as db:
        plan = db.query(Plan).filter_by(slug="free").one()
        row = next(e for e in plan.entitlements if e.key == "services")
        row.value = 7
        db.commit()
        quotas.seed_plans(db)
        db.commit()
        assert quotas.entitlements(db, plan.id)["services"] == 7


def test_usage_is_summed_and_warns(user):
    org = user["org_id"]
    with SessionLocal() as db:
        quotas.record_usage(db, org, "instance_seconds", 1700 * 3600)  # 1,700 of 2,000 hours
        quotas.record_usage(db, org, "build_seconds", 30 * 60)
        db.commit()
        _, lines = quotas.usage_report(db, org)
    by_key = {ln.key: ln for ln in lines}
    assert by_key["instance_hours"].used == 1700 and by_key["instance_hours"].state == "warning"
    assert by_key["build_minutes"].used == 30 and by_key["build_minutes"].state == "ok"
    assert by_key["database_storage_mb"].state == "not_measured"


def test_exhausted_build_minutes_block_deploys(user, jobs):
    org = user["org_id"]
    with SessionLocal() as db:
        quotas.record_usage(db, org, "build_seconds", 500 * 60)
        db.commit()
    c = user["client"]
    p = make_project(c, org)
    r = c.post("/api/services", json=service_payload(p["id"]))
    assert r.status_code == 402 and "Build minutes" in r.json()["detail"]


def test_monthly_reset_rolls_period(user):
    org = user["org_id"]
    with SessionLocal() as db:
        acct = quotas.ensure_billing_account(db, org)
        quotas.record_usage(db, org, "instance_seconds", 3600)
        db.commit()
        old_start = acct.current_period_start
        rolled = quotas.roll_period_if_needed(db, acct, now=datetime(2099, 1, 15, tzinfo=timezone.utc))
        db.commit()
        assert rolled and acct.current_period_start == datetime(2099, 1, 1, tzinfo=timezone.utc)
        assert quotas.usage_totals(db, org, acct.current_period_start) == {}
        # history kept
        assert db.query(UsageRecord).filter_by(period_start=old_start).count() == 1


def test_usage_endpoint_shape(user):
    r = user["client"].get(f"/api/orgs/{user['org_id']}/usage").json()
    assert r["plan"]["slug"] == "free"
    assert {ln["key"] for ln in r["lines"]} >= {"instance_hours", "build_minutes", "services"}


def test_public_plans_endpoint_is_data_driven(client):
    plans = client.get("/api/plans").json()
    free = next(p for p in plans if p["slug"] == "free")
    assert free["is_available"] is True
    pro = next(p for p in plans if p["slug"] == "pro")
    assert pro["is_available"] is False  # proposed, not sold
    pro_ent = {e["key"]: e["value"] for e in pro["entitlements"]}
    assert pro_ent["cpu_millicores_per_instance"] == 2000 and pro_ent["ram_mb_per_instance"] == 2560
