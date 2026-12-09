"""Deployment state machine. All status changes go through ``transition`` and are persisted
as DeploymentEvent rows, so the UI can only show what the pipeline actually reported."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Deployment, DeploymentEvent
from app.models.base import utcnow

QUEUED, PREPARING, BUILDING, DEPLOYING, LIVE = "queued", "preparing", "building", "deploying", "live"
FAILED, CANCELLED, SUPERSEDED = "failed", "cancelled", "superseded"

ALL_STATUSES = (QUEUED, PREPARING, BUILDING, DEPLOYING, LIVE, FAILED, CANCELLED, SUPERSEDED)
TERMINAL = frozenset({FAILED, CANCELLED, SUPERSEDED})
IN_PROGRESS = frozenset({QUEUED, PREPARING, BUILDING, DEPLOYING})

TRANSITIONS: dict[str, frozenset[str]] = {
    QUEUED: frozenset({PREPARING, CANCELLED, FAILED, SUPERSEDED}),
    PREPARING: frozenset({BUILDING, DEPLOYING, CANCELLED, FAILED}),  # rollback skips the build
    BUILDING: frozenset({DEPLOYING, CANCELLED, FAILED}),
    DEPLOYING: frozenset({LIVE, CANCELLED, FAILED, SUPERSEDED}),  # a newer deploy went live first
    LIVE: frozenset({SUPERSEDED}),
    FAILED: frozenset(),
    CANCELLED: frozenset(),
    SUPERSEDED: frozenset(),
}


class InvalidTransition(Exception):
    def __init__(self, current: str, target: str):
        super().__init__(f"Cannot move deployment from '{current}' to '{target}'")
        self.current, self.target = current, target


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, frozenset())


def transition(db: Session, deployment: Deployment, target: str, message: str = "") -> DeploymentEvent:
    current = deployment.status
    if not can_transition(current, target):
        raise InvalidTransition(current, target)
    now = utcnow()
    deployment.status = target
    if target == PREPARING and deployment.started_at is None:
        deployment.started_at = now
    if target == BUILDING:
        deployment.build_status = "running"
    elif target == DEPLOYING and deployment.build_status == "running":
        deployment.build_status = "succeeded"
    if target in TERMINAL or target == LIVE:
        deployment.completed_at = deployment.completed_at or now
    if target == FAILED:
        deployment.error_message = message or deployment.error_message
        if deployment.build_status in ("pending", "running") and current in (QUEUED, PREPARING, BUILDING):
            deployment.build_status = "failed" if current == BUILDING else "skipped"
    if target == CANCELLED and deployment.build_status in ("pending", "running"):
        deployment.build_status = "cancelled"
    event = DeploymentEvent(deployment_id=deployment.id, from_status=current, to_status=target, message=message[:1000])
    db.add(event)
    return event
