from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import UTCDateTime, IdMixin, TimestampMixin, utcnow


class Deployment(IdMixin, TimestampMixin, Base):
    __tablename__ = "deployments"

    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # manual | git_push | redeploy | rollback
    trigger: Mapped[str] = mapped_column(String(20), default="manual", nullable=False)
    # queued | preparing | building | deploying | live | failed | cancelled | superseded
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False, index=True)
    # pending | running | succeeded | failed | cancelled | skipped
    build_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    branch: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    # Region the deploy ran in (copied from the service; services cannot change region).
    region: Mapped[str] = mapped_column(String(32), default="local", nullable=False)
    commit_sha: Mapped[str | None] = mapped_column(String(40))
    commit_message: Mapped[str | None] = mapped_column(String(500))
    image_ref: Mapped[str | None] = mapped_column(String(255))
    container_id: Mapped[str | None] = mapped_column(String(128))
    rollback_of_id: Mapped[str | None] = mapped_column(ForeignKey("deployments.id", ondelete="SET NULL"))
    error_message: Mapped[str | None] = mapped_column(Text)
    # Immutable copy of the service configuration used for this deployment.
    config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(default=False, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class DeploymentEvent(IdMixin, Base):
    """Append-only record of every state transition."""

    __tablename__ = "deployment_events"

    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployments.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class LogLine(Base):
    __tablename__ = "log_lines"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployments.id", ondelete="CASCADE"))
    stream: Mapped[str] = mapped_column(String(10), nullable=False)  # build | deploy | runtime
    level: Mapped[str] = mapped_column(String(10), default="info", nullable=False)  # info | warn | error
    message: Mapped[str] = mapped_column(Text, nullable=False)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


Index("ix_log_lines_service_stream_id", LogLine.service_id, LogLine.stream, LogLine.id)
Index("ix_log_lines_deployment_id", LogLine.deployment_id, LogLine.id)


class ServiceMetric(IdMixin, Base):
    """Samples reported by the runtime agent from the container runtime (never synthesized)."""

    __tablename__ = "service_metrics"

    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    cpu_percent: Mapped[float | None] = mapped_column(Float)
    memory_bytes: Mapped[int | None] = mapped_column(BigInteger)
    memory_limit_bytes: Mapped[int | None] = mapped_column(BigInteger)
    net_rx_bytes: Mapped[int | None] = mapped_column(BigInteger)
    net_tx_bytes: Mapped[int | None] = mapped_column(BigInteger)
    restart_count: Mapped[int | None] = mapped_column(Integer)
    healthy: Mapped[bool | None] = mapped_column()


Index("ix_service_metrics_service_ts", ServiceMetric.service_id, ServiceMetric.ts)
