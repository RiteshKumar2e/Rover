from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import admin_user, current_user
from app.core.db import get_db
from app.models import Region, User
from app.services import regions as reg
from app.services.audit import audit

router = APIRouter(prefix="/api", tags=["regions"])


@router.get("/regions")
def list_regions(country: str | None = Query(None, min_length=2, max_length=2), user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    """Regions with live availability. `country` (ISO code from the browser's locale/timezone)
    biases the suggested default; India is preferred otherwise."""
    data = reg.catalog(db, country)
    db.commit()
    return data


@router.get("/regions/{region_id}/availability")
def region_availability(region_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = reg.get_enabled(db, region_id)
    return reg.view(r, reg.ONLINE())


class RegionPatch(BaseModel):
    enabled: bool | None = None
    recommended: bool | None = None
    is_default: bool | None = None
    provider: str | None = Field(None, max_length=32)
    provider_region_id: str | None = Field(None, max_length=64)


@router.get("/admin/regions")
def admin_regions(user: User = Depends(admin_user), db: Session = Depends(get_db)):
    data = reg.catalog(db)
    db.commit()
    return data


@router.patch("/admin/regions/{region_id}")
def admin_update_region(region_id: str, body: RegionPatch, user: User = Depends(admin_user),
                        db: Session = Depends(get_db)):
    reg.seed_regions(db)
    r = db.get(Region, region_id)
    if r is None:
        raise HTTPException(404, "Region not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("is_default"):
        for other in db.scalars(select(Region).where(Region.is_default.is_(True))):
            other.is_default = False
    if changes.get("recommended"):
        for other in db.scalars(select(Region).where(Region.recommended.is_(True), Region.group == r.group)):
            other.recommended = False
    for k, v in changes.items():
        setattr(r, k, v)
    audit(db, "admin.region_updated", actor_id=user.id, target_type="region", target_id=r.id, changes=changes)
    db.commit()
    return reg.view(r, reg.ONLINE())
