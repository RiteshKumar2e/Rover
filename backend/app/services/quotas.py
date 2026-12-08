"""Plans, entitlements, usage and quota enforcement.

All limits live in the plans/plan_entitlements tables. Nothing here or in the frontend
hardcodes a number; the seed values below are only the initial *proposed* free tier and
can be changed by an admin through the API without a code change.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import BillingAccount, Domain, Plan, PlanEntitlement, Service, UsageRecord
from app.models.base import utcnow

UNLIMITED = -1

# key: (label, unit, usage metric or None, divisor converting raw usage into the unit)
ENTITLEMENT_KEYS: dict[str, tuple[str, str]] = {
    "instance_hours": ("Instance hours", "hours"),
    "bandwidth_gb": ("Bandwidth", "GB"),
    "services": ("Services", "count"),
    "custom_domains": ("Custom domains", "count"),
    "ram_mb_per_instance": ("RAM per instance", "MB"),
    "cpu_millicores_per_instance": ("CPU per instance", "millicores"),
    "build_minutes": ("Build minutes", "minutes"),
    "database_storage_mb": ("Database storage", "MB"),
    "sleep_after_idle_minutes": ("Sleep after inactivity", "minutes"),
}

METERED = {  # entitlement key -> (usage metric, raw units per entitlement unit)
    "instance_hours": ("instance_seconds", 3600),
    "build_minutes": ("build_seconds", 60),
    "bandwidth_gb": ("bandwidth_bytes", 1000**3),
}

PROPOSED_PLANS = [
    {
        "slug": "free", "name": "Rover Free", "price_cents_monthly": 0, "sort_order": 0, "is_available": True,
        "description": "Proposed free tier for hobby projects. Free services may sleep after inactivity.",
        "entitlements": {
            "instance_hours": 2000, "bandwidth_gb": 10, "services": 25, "custom_domains": 3,
            "ram_mb_per_instance": 750, "cpu_millicores_per_instance": 1000, "build_minutes": 500,
            "database_storage_mb": 1024, "sleep_after_idle_minutes": 10,
        },
    },
    {
        "slug": "pro", "name": "Rover Pro", "price_cents_monthly": 0, "sort_order": 1, "is_available": False,
        "description": "Proposed paid tier. Pricing not set; not yet commercially available.",
        "entitlements": {
            "instance_hours": UNLIMITED, "bandwidth_gb": 100, "services": 100, "custom_domains": 50,
            "ram_mb_per_instance": 2560, "cpu_millicores_per_instance": 2000, "build_minutes": 3000,
            "database_storage_mb": 10240, "sleep_after_idle_minutes": 0,
        },
    },
]


def seed_plans(db: Session) -> None:
    """Insert proposed plans if missing. Never overwrites admin-edited values."""
    for spec in PROPOSED_PLANS:
        plan = db.scalar(select(Plan).where(Plan.slug == spec["slug"]))
        if plan is None:
            plan = Plan(slug=spec["slug"], name=spec["name"], description=spec["description"],
                        price_cents_monthly=spec["price_cents_monthly"], sort_order=spec["sort_order"],
                        is_available=spec["is_available"])
            db.add(plan)
            db.flush()
        existing = {e.key for e in plan.entitlements}
        for key, value in spec["entitlements"].items():
            if key not in existing:
                db.add(PlanEntitlement(plan_id=plan.id, key=key, value=value, unit=ENTITLEMENT_KEYS[key][1]))
    db.flush()


def month_period(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    days = calendar.monthrange(start.year, start.month)[1]
    return start, start + timedelta(days=days)


def ensure_billing_account(db: Session, org_id: str) -> BillingAccount:
    acct = db.scalar(select(BillingAccount).where(BillingAccount.organization_id == org_id))
    if acct is None:
        plan = db.scalar(select(Plan).where(Plan.slug == get_settings().default_plan_slug))
        if plan is None:
            seed_plans(db)
            plan = db.scalar(select(Plan).where(Plan.slug == get_settings().default_plan_slug))
        start, end = month_period(utcnow())
        acct = BillingAccount(organization_id=org_id, plan_id=plan.id, current_period_start=start,
                              current_period_end=end)
        db.add(acct)
        db.flush()
    return acct


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def roll_period_if_needed(db: Session, acct: BillingAccount, now: datetime | None = None) -> bool:
    """Monthly reset: advance the billing period once it has ended. Usage is keyed by
    period_start, so a new period naturally starts from zero while history is kept."""
    now = now or utcnow()
    rolled = False
    while _aware(acct.current_period_end) <= now:
        acct.current_period_start, acct.current_period_end = month_period(_aware(acct.current_period_end))
        rolled = True
    return rolled


def entitlements(db: Session, plan_id: str) -> dict[str, int]:
    rows = db.scalars(select(PlanEntitlement).where(PlanEntitlement.plan_id == plan_id)).all()
    return {r.key: r.value for r in rows}


def usage_totals(db: Session, org_id: str, period_start: datetime) -> dict[str, int]:
    rows = db.execute(
        select(UsageRecord.metric, func.coalesce(func.sum(UsageRecord.quantity), 0))
        .where(UsageRecord.organization_id == org_id, UsageRecord.period_start == period_start)
        .group_by(UsageRecord.metric)
    ).all()
    return {metric: int(total) for metric, total in rows}


@dataclass
class QuotaLine:
    key: str
    label: str
    unit: str
    limit: int
    used: float | None  # None when the platform does not measure it yet
    percent: float | None
    state: str  # ok | warning | exceeded | unlimited | not_measured


WARNING_THRESHOLD = 0.8


def _line(key: str, limit: int, used: float | None) -> QuotaLine:
    label, unit = ENTITLEMENT_KEYS.get(key, (key, "count"))
    if used is None:
        return QuotaLine(key, label, unit, limit, None, None, "not_measured")
    if limit == UNLIMITED:
        return QuotaLine(key, label, unit, limit, used, None, "unlimited")
    pct = (used / limit * 100) if limit > 0 else 100.0
    state = "exceeded" if used >= limit else ("warning" if used >= limit * WARNING_THRESHOLD else "ok")
    return QuotaLine(key, label, unit, limit, round(used, 2), round(pct, 1), state)


def _bandwidth_metered() -> bool:
    s = get_settings()
    return bool(s.meter_bandwidth and s.traefik_container)


def usage_report(db: Session, org_id: str) -> tuple[BillingAccount, list[QuotaLine]]:
    acct = ensure_billing_account(db, org_id)
    roll_period_if_needed(db, acct)
    ent = entitlements(db, acct.plan_id)
    totals = usage_totals(db, org_id, acct.current_period_start)
    counts = {
        "services": db.scalar(select(func.count()).select_from(Service).where(
            Service.organization_id == org_id, Service.deleted_at.is_(None))) or 0,
        "custom_domains": db.scalar(select(func.count()).select_from(Domain).where(
            Domain.organization_id == org_id, Domain.kind == "custom", Domain.deleted_at.is_(None))) or 0,
    }
    lines = []
    for key, limit in ent.items():
        if key in METERED:
            metric, div = METERED[key]
            # Bandwidth is counted from Traefik's metrics; without metering, report it honestly as unmeasured.
            unmeasured = metric == "bandwidth_bytes" and metric not in totals and not _bandwidth_metered()
            used = None if unmeasured else totals.get(metric, 0) / div
            lines.append(_line(key, limit, used))
        elif key in counts:
            lines.append(_line(key, limit, counts[key]))
        elif key == "database_storage_mb":
            lines.append(_line(key, limit, None))
        else:  # per-instance sizes and policies are limits, not consumption
            label, unit = ENTITLEMENT_KEYS.get(key, (key, "count"))
            lines.append(QuotaLine(key, label, unit, limit, None, None, "limit"))
    order = list(ENTITLEMENT_KEYS)
    lines.sort(key=lambda line: order.index(line.key) if line.key in order else 99)
    return acct, lines


class QuotaExceeded(Exception):
    def __init__(self, key: str, message: str):
        super().__init__(message)
        self.key = key


def check_can_create(db: Session, org_id: str, key: str) -> None:
    """Raise QuotaExceeded if creating one more `services` / `custom_domains` would exceed the plan."""
    acct, lines = usage_report(db, org_id)
    line = next((ln for ln in lines if ln.key == key), None)
    if line and line.limit != UNLIMITED and line.used is not None and line.used + 1 > line.limit:
        raise QuotaExceeded(key, f"{line.label} limit reached ({line.limit} on your plan)")


def check_can_run(db: Session, org_id: str) -> None:
    """Block new builds when monthly build minutes, instance hours or bandwidth are exhausted.
    Running services keep serving."""
    _, lines = usage_report(db, org_id)
    for line in lines:
        if line.key in ("build_minutes", "instance_hours", "bandwidth_gb") and line.state == "exceeded":
            verb = "is" if line.key == "bandwidth_gb" else "are"
            raise QuotaExceeded(line.key, f"{line.label} for this billing period {verb} used up")


def instance_limits(db: Session, org_id: str) -> tuple[int, int]:
    acct = ensure_billing_account(db, org_id)
    ent = entitlements(db, acct.plan_id)
    return ent.get("ram_mb_per_instance", 512), ent.get("cpu_millicores_per_instance", 500)


def record_usage(db: Session, org_id: str, metric: str, quantity: int, *, service_id: str | None = None,
                 deployment_id: str | None = None) -> None:
    if quantity <= 0:
        return
    acct = ensure_billing_account(db, org_id)
    roll_period_if_needed(db, acct)
    db.add(UsageRecord(organization_id=org_id, service_id=service_id, deployment_id=deployment_id,
                       metric=metric, quantity=quantity, period_start=acct.current_period_start))
