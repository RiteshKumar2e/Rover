from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.base import UTCDateTime, IdMixin, TimestampMixin, utcnow


class Plan(IdMixin, TimestampMixin, Base):
    __tablename__ = "plans"

    slug: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    price_cents_monthly: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Only plans marked available are offered for sign-up; others are shown as "proposed".
    is_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    entitlements: Mapped[list[PlanEntitlement]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="PlanEntitlement.key"
    )


class PlanEntitlement(IdMixin, TimestampMixin, Base):
    """One configurable limit of a plan. Admins edit these rows; no code changes needed."""

    __tablename__ = "plan_entitlements"
    __table_args__ = (UniqueConstraint("plan_id", "key", name="uq_plan_entitlement_key"),)

    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[int] = mapped_column(BigInteger, nullable=False)  # -1 = unlimited
    unit: Mapped[str] = mapped_column(String(20), default="count", nullable=False)

    plan: Mapped[Plan] = relationship(back_populates="entitlements")


class BillingAccount(IdMixin, TimestampMixin, Base):
    __tablename__ = "billing_accounts"

    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), unique=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    current_period_start: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    current_period_end: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    external_customer_id: Mapped[str | None] = mapped_column(String(255))

    plan: Mapped[Plan] = relationship()


class UsageRecord(IdMixin, Base):
    """Metered usage. Summed per billing period; never edited after write."""

    __tablename__ = "usage_records"

    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    service_id: Mapped[str | None] = mapped_column(ForeignKey("services.id", ondelete="SET NULL"))
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployments.id", ondelete="SET NULL"))
    metric: Mapped[str] = mapped_column(String(32), nullable=False)  # instance_seconds | build_seconds | bandwidth_bytes
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    period_start: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


Index("ix_usage_org_period_metric", UsageRecord.organization_id, UsageRecord.period_start, UsageRecord.metric)
