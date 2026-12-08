"""Domains, usage & billing, plans (incl. admin edits) and notifications."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import admin_user, current_user, get_service, membership
from app.core.config import get_settings
from app.core.db import get_db
from app.models import Domain, Notification, Plan, PlanEntitlement, Service, UsageRecord, User
from app.models.base import utcnow
from app.schemas.resources import DomainIn, EntitlementPatch, PlanPatch
from app.security.crypto import new_token
from app.services import dns_verify
from app.services.audit import audit
from app.services.quotas import ENTITLEMENT_KEYS, METERED, QuotaExceeded, check_can_create, usage_report
from app.services.serializers import domain_dict
from app.workers.queue import QueueUnavailable, enqueue

router = APIRouter(prefix="/api", tags=["platform"])


# ---- domains ------------------------------------------------------------------------
@router.get("/orgs/{org_id}/domains")
def list_domains(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    rows = db.execute(select(Domain, Service.name).join(Service, Service.id == Domain.service_id).where(
        Domain.organization_id == org_id, Domain.deleted_at.is_(None)).order_by(Domain.created_at)).all()
    return [{**domain_dict(d), "service_name": name} for d, name in rows]


@router.get("/services/{service_id}/domains")
def service_domains(service_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    rows = db.scalars(select(Domain).where(Domain.service_id == svc.id, Domain.deleted_at.is_(None))
                      .order_by(Domain.created_at)).all()
    return [domain_dict(d) for d in rows]


UNVERIFIED_CLAIM_TTL = timedelta(hours=24)


@router.post("/services/{service_id}/domains", status_code=201)
def add_domain(service_id: str, body: DomainIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    svc = get_service(db, user, service_id)
    base = get_settings().deployment_base_domain.lower()
    if body.hostname == base or body.hostname.endswith("." + base):
        raise HTTPException(422, "Subdomains of the platform domain are assigned automatically")
    existing = db.scalar(select(Domain).where(Domain.hostname == body.hostname))
    if existing is not None:
        created = existing.created_at if existing.created_at.tzinfo else existing.created_at.replace(tzinfo=utcnow().tzinfo)
        stale_claim = (existing.kind == "custom" and existing.verified_at is None
                       and existing.organization_id != svc.organization_id
                       and utcnow() - created > UNVERIFIED_CLAIM_TTL)
        if not stale_claim:
            raise HTTPException(409, "This domain is already in use")
        # Someone else added this name but never proved they own it (DNS TXT). An unverified claim must not
        # block the real owner forever; it never routed traffic, so releasing it changes nothing live.
        audit(db, "domain.claim_released", org_id=existing.organization_id, target_type="domain",
              target_id=existing.id, hostname=existing.hostname, reason="unverified claim expired")
        db.delete(existing)
        db.flush()
    try:
        check_can_create(db, svc.organization_id, "custom_domains")
    except QuotaExceeded as exc:
        raise HTTPException(402, str(exc)) from exc
    d = Domain(service_id=svc.id, organization_id=svc.organization_id, hostname=body.hostname, kind="custom",
               verification_token=f"rover-verify-{new_token(18)}", certificate_status="awaiting_verification")
    db.add(d)
    audit(db, "domain.added", org_id=svc.organization_id, actor_id=user.id, target_type="domain",
          target_id=d.id, hostname=body.hostname)
    db.commit()
    return domain_dict(d)


def _get_domain(db: Session, user: User, domain_id: str) -> Domain:
    d = db.get(Domain, domain_id)
    if d is None or d.deleted_at is not None:
        raise HTTPException(404, "Domain not found")
    membership(db, user, d.organization_id)
    return d


def _sync_routes(db: Session, service_id: str) -> None:
    svc = db.get(Service, service_id)
    try:
        enqueue("sync_routes", region=svc.region if svc else "local", service_id=service_id)
    except QueueUnavailable:
        pass  # routes are also reconciled on the next deploy / runtime sweep


@router.post("/domains/{domain_id}/verify")
def verify_domain(domain_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get_domain(db, user, domain_id)
    if d.kind != "custom":
        return domain_dict(d)
    result = dns_verify.check(d.hostname, d.verification_token, get_settings().custom_domain_target)
    d.last_checked_at = utcnow()
    if result["txt_verified"] and d.verified_at is None:
        d.verified_at = utcnow()
        tls = get_settings().deployment_url_scheme == "https"
        # Traefik requests the certificate from Let's Encrypt once the route exists.
        d.certificate_status = "requested" if tls else "not_configured"
        audit(db, "domain.verified", org_id=d.organization_id, actor_id=user.id, target_type="domain", target_id=d.id,
              hostname=d.hostname)
        db.commit()
        _sync_routes(db, d.service_id)
    db.commit()
    return {**domain_dict(d), "check": result}


@router.delete("/domains/{domain_id}", status_code=204)
def delete_domain(domain_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _get_domain(db, user, domain_id)
    if d.kind in ("generated", "tunnel"):
        raise HTTPException(409, "The generated service URL cannot be removed")
    d.deleted_at = utcnow()
    d.hostname = f"deleted-{d.id}.{d.hostname}"[:253]
    audit(db, "domain.removed", org_id=d.organization_id, actor_id=user.id, target_type="domain", target_id=d.id,
          hostname=d.hostname)
    db.commit()
    _sync_routes(db, d.service_id)
    return Response(status_code=204)


# ---- usage & plans --------------------------------------------------------------------
def _plan_dict(p: Plan) -> dict:
    return {"id": p.id, "slug": p.slug, "name": p.name, "description": p.description,
            "price_cents_monthly": p.price_cents_monthly, "is_available": p.is_available, "is_public": p.is_public,
            "entitlements": [{"key": e.key, "label": ENTITLEMENT_KEYS.get(e.key, (e.key,))[0], "value": e.value,
                              "unit": e.unit} for e in p.entitlements]}


@router.get("/plans")
def public_plans(db: Session = Depends(get_db)):
    rows = db.scalars(select(Plan).where(Plan.is_public.is_(True)).order_by(Plan.sort_order)).all()
    return [_plan_dict(p) for p in rows]


@router.get("/orgs/{org_id}/usage")
def org_usage(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    acct, lines = usage_report(db, org_id)
    history_rows = db.execute(select(UsageRecord.period_start, UsageRecord.metric, func.sum(UsageRecord.quantity))
                              .where(UsageRecord.organization_id == org_id)
                              .group_by(UsageRecord.period_start, UsageRecord.metric)
                              .order_by(UsageRecord.period_start.desc())).all()
    history: dict = {}
    divisors = {metric: (key, div) for key, (metric, div) in METERED.items()}
    for start, metric, total in history_rows:
        key, div = divisors.get(metric, (metric, 1))
        history.setdefault(start.isoformat(), {})[key] = round(int(total) / div, 2)
    db.commit()
    return {
        "plan": _plan_dict(acct.plan),
        "period": {"start": acct.current_period_start, "end": acct.current_period_end},
        "lines": [line.__dict__ for line in lines],
        "history": [{"period_start": k, "totals": v} for k, v in history.items()],
    }


@router.patch("/admin/plans/{slug}")
def admin_update_plan(slug: str, body: PlanPatch, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    plan = db.scalar(select(Plan).where(Plan.slug == slug))
    if plan is None:
        raise HTTPException(404, "Plan not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(plan, k, v)
    audit(db, "admin.plan_updated", actor_id=user.id, target_type="plan", target_id=plan.id,
          changes=body.model_dump(exclude_unset=True))
    db.commit()
    return _plan_dict(plan)


@router.put("/admin/plans/{slug}/entitlements")
def admin_set_entitlements(slug: str, body: EntitlementPatch, user: User = Depends(admin_user),
                           db: Session = Depends(get_db)):
    plan = db.scalar(select(Plan).where(Plan.slug == slug))
    if plan is None:
        raise HTTPException(404, "Plan not found")
    for key, value in body.values.items():
        if key not in ENTITLEMENT_KEYS:
            raise HTTPException(422, f"Unknown entitlement '{key}'")
        if value < -1:
            raise HTTPException(422, "Use -1 for unlimited")
        row = db.scalar(select(PlanEntitlement).where(PlanEntitlement.plan_id == plan.id, PlanEntitlement.key == key))
        if row is None:
            db.add(PlanEntitlement(plan_id=plan.id, key=key, value=value, unit=ENTITLEMENT_KEYS[key][1]))
        else:
            row.value = value
    audit(db, "admin.entitlements_updated", actor_id=user.id, target_type="plan", target_id=plan.id,
          values=body.values)
    db.commit()
    db.refresh(plan)
    return _plan_dict(plan)


# ---- notifications --------------------------------------------------------------------
@router.get("/notifications")
def list_notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.created_at.desc()).limit(50)).all()
    return [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link,
             "read": n.read_at is not None, "created_at": n.created_at} for n in rows]


@router.delete("/notifications", status_code=204)
def clear_notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Delete every notification of the signed-in user (only their own)."""
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    db.commit()
    return Response(status_code=204)


@router.post("/notifications/read-all", status_code=204)
def read_all(user: User = Depends(current_user), db: Session = Depends(get_db)):
    for n in db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))):
        n.read_at = utcnow()
    db.commit()
    return Response(status_code=204)
