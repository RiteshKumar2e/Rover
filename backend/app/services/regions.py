"""Deployment regions.

A region is deployable only while at least one Rover worker serving it is online. Workers are
started with ROVER_REGION=<region id>, consume only that region's queue, and write a heartbeat
to Redis every 30 seconds. The `provider` / `provider_region_id` fields record where the
administrator runs those worker hosts (e.g. an Azure VM in centralindia); Rover does not create
cloud machines itself.
"""
from __future__ import annotations

import socket
from typing import Callable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Region

HEARTBEAT_TTL = 90  # seconds; workers refresh every 30 s
GROUP_ORDER = ["India", "Asia Pacific", "Europe", "North America", "Self-hosted", "Other"]

# Seeded once; administrators edit rows afterwards (never overwritten).
CATALOG: list[dict] = [
    dict(id="centralindia", name="Central India", city="Pune", country="India", country_code="IN", group="India",
         provider="azure", provider_region_id="centralindia", recommended=True, is_default=True, sort_order=10),
    dict(id="westindia", name="West India", city="Mumbai", country="India", country_code="IN", group="India",
         provider="azure", provider_region_id="westindia", sort_order=11),
    dict(id="southindia", name="South India", city="Chennai", country="India", country_code="IN", group="India",
         provider="azure", provider_region_id="southindia", sort_order=12),
    dict(id="indiasouthcentral", name="India South Central", city="Hyderabad", country="India", country_code="IN",
         group="India", provider="azure", provider_region_id="indiasouthcentral", sort_order=13),
    dict(id="southeastasia", name="Southeast Asia", city="Singapore", country="Singapore", country_code="SG",
         group="Asia Pacific", provider="azure", provider_region_id="southeastasia", sort_order=20),
    dict(id="japaneast", name="Japan East", city="Tokyo", country="Japan", country_code="JP", group="Asia Pacific",
         provider="azure", provider_region_id="japaneast", sort_order=21),
    dict(id="eastasia", name="East Asia", city="Hong Kong", country="Hong Kong", country_code="HK",
         group="Asia Pacific", provider="azure", provider_region_id="eastasia", sort_order=22),
    dict(id="westeurope", name="West Europe", city="Amsterdam", country="Netherlands", country_code="NL",
         group="Europe", provider="azure", provider_region_id="westeurope", sort_order=30),
    dict(id="eastus", name="East US", city="Virginia", country="United States", country_code="US",
         group="North America", provider="azure", provider_region_id="eastus", sort_order=40),
    dict(id="local", name="Local worker", city="This machine", country="", country_code="", group="Self-hosted",
         provider="self-hosted", provider_region_id="local", sort_order=90),
]


def seed_regions(db: Session) -> None:
    have = set(db.scalars(select(Region.id)))
    for spec in CATALOG:
        if spec["id"] not in have:
            db.add(Region(**spec))
    db.flush()


def heartbeat_key(region: str, host: str | None = None) -> str:
    return f"rover:worker:{region}:{host or socket.gethostname()}"


def queue_name(region: str) -> str:
    return f"rover:queue:{region}"


def _online_from_redis() -> set[str]:
    try:
        import redis

        r = redis.Redis.from_url(get_settings().redis_url, socket_timeout=1, socket_connect_timeout=1)
        return {k.decode().split(":")[2] for k in r.scan_iter(match="rover:worker:*", count=500)}
    except Exception:
        return set()  # queue unreachable: no region is deployable, reported honestly


# Swappable in tests.
ONLINE: Callable[[], set[str]] = _online_from_redis


def view(r: Region, online: set[str]) -> dict:
    live = r.id in online
    if not r.enabled:
        reason = "Disabled by an administrator"
    elif not live:
        reason = "No Rover worker online in this region"
    else:
        reason = None
    return {
        "id": r.id, "name": r.name, "city": r.city, "country": r.country, "country_code": r.country_code,
        "group": r.group, "provider": r.provider, "provider_region_id": r.provider_region_id,
        "enabled": r.enabled, "worker_online": live, "available": r.enabled and live,
        "unavailable_reason": reason, "recommended": r.recommended, "is_default": r.is_default,
        "last_error": r.last_error,
    }


def catalog(db: Session, prefer_country: str | None = None) -> dict:
    seed_regions(db)
    online = ONLINE()
    rows = db.scalars(select(Region)).all()
    rows.sort(key=lambda r: (GROUP_ORDER.index(r.group) if r.group in GROUP_ORDER else 99, r.sort_order, r.name))
    regions = [view(r, online) for r in rows]
    return {"default_region": pick_default(regions, prefer_country), "regions": regions}


def pick_default(regions: list[dict], prefer_country: str | None = "IN") -> str | None:
    """India-first: recommended available region in the preferred country, then the admin default,
    then any available region. None when nothing is deployable."""
    available = [r for r in regions if r["available"]]
    pref = (prefer_country or "IN").upper()
    for pool in (
        [r for r in available if r["country_code"] == pref and r["recommended"]],
        [r for r in available if r["country_code"] == pref],
        [r for r in available if r["is_default"]],
        [r for r in available if r["recommended"]],
        available,
    ):
        if pool:
            return pool[0]["id"]
    return None


def get_enabled(db: Session, region_id: str) -> Region:
    seed_regions(db)
    r = db.get(Region, region_id)
    if r is None:
        raise HTTPException(422, f"Unknown region '{region_id}'")
    if not r.enabled:
        raise HTTPException(409, f"Region {r.name} is not enabled")
    return r


def require_deployable(db: Session, region_id: str) -> Region:
    """Refuse instead of deploying anywhere else."""
    r = get_enabled(db, region_id)
    if region_id not in ONLINE():
        raise HTTPException(409, f"No Rover worker is online in {r.name} ({r.city or r.id}). "
                                 "The deploy was not started; nothing was sent to another region.")
    return r
