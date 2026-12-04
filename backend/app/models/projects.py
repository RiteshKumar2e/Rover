from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.base import UTCDateTime, IdMixin, SoftDeleteMixin, TimestampMixin


class Project(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "projects"

    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    # active | suspending | suspended | resuming | suspend_failed | resume_failed
    # (state machine in app/services/project_lifecycle.py)
    lifecycle_status: Mapped[str] = mapped_column(String(20), default="active", server_default="active",
                                                  nullable=False)
    suspended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # The suspend/resume operation that last changed lifecycle_status.
    lifecycle_operation_id: Mapped[str | None] = mapped_column(String(32))

    services: Mapped[list[Service]] = relationship(back_populates="project")


class Service(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "services"

    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Globally unique: it becomes the generated hostname {slug}.{DEPLOYMENT_BASE_DOMAIN}.
    slug: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="web_service", nullable=False)  # web_service (static sites were converted in migration 0008)
    # created | deploying | live | failed | stopped | suspended
    status: Mapped[str] = mapped_column(String(20), default="created", nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(32), default="local", nullable=False)
    instance_type: Mapped[str] = mapped_column(String(32), default="free", nullable=False)
    auto_deploy: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    current_deployment_id: Mapped[str | None] = mapped_column(String(32))
    container_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_active_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Status the service had when its project was suspended; resume restores exactly this.
    status_before_suspend: Mapped[str | None] = mapped_column(String(20))

    project: Mapped[Project] = relationship(back_populates="services")
    configuration: Mapped[ServiceConfiguration] = relationship(
        back_populates="service", uselist=False, cascade="all, delete-orphan"
    )
    repository: Mapped[RepositoryConnection | None] = relationship(
        back_populates="service", uselist=False, cascade="all, delete-orphan"
    )


class ProjectOperation(IdMixin, TimestampMixin, Base):
    """One suspend or resume of a project. Each affected service is tracked as its own item."""
    __tablename__ = "project_operations"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # suspend | resume
    # running | succeeded | partial | failed
    status: Mapped[str] = mapped_column(String(16), default="running", nullable=False, index=True)
    actor_id: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    items: Mapped[list[ProjectOperationItem]] = relationship(
        back_populates="operation", cascade="all, delete-orphan", order_by="ProjectOperationItem.created_at")


class ProjectOperationItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "project_operation_items"

    operation_id: Mapped[str] = mapped_column(ForeignKey("project_operations.id", ondelete="CASCADE"), index=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    # The service's status when the operation started.
    prior_status: Mapped[str] = mapped_column(String(20), nullable=False)
    # stop | start (a worker job on the service's region) | none (record-only, nothing was running)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)  # pending | done | failed
    detail: Mapped[str | None] = mapped_column(Text)

    operation: Mapped[ProjectOperation] = relationship(back_populates="items")


class ServiceConfiguration(IdMixin, TimestampMixin, Base):
    __tablename__ = "service_configurations"

    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), unique=True)
    runtime: Mapped[str] = mapped_column(String(20), nullable=False)  # auto | node | python | go | rust | java | docker
    root_directory: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    build_command: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start_command: Mapped[str] = mapped_column(Text, default="", nullable=False)
    publish_directory: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    dockerfile_path: Mapped[str] = mapped_column(String(255), default="Dockerfile", nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=10000, nullable=False)
    health_check_path: Mapped[str] = mapped_column(String(255), default="/", nullable=False)
    # Fields the user set by hand. Detection refreshes never change these without the user asking.
    overridden_fields: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Latest suggestion for this service's root (runtime, commands, evidence, confidence) and its commit.
    detection: Mapped[dict | None] = mapped_column(JSON)
    detected_commit_sha: Mapped[str | None] = mapped_column(String(40))
    detected_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    service: Mapped[Service] = relationship(back_populates="configuration")


class RepoInspection(IdMixin, TimestampMixin, Base):
    """Cached result of inspecting one repository commit (tree + manifests). Commits are immutable."""
    __tablename__ = "repo_inspections"
    __table_args__ = (UniqueConstraint("repo_full_name", "commit_sha", name="uq_repo_inspection_commit"),)

    repo_full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    result: Mapped[dict] = mapped_column(JSON, nullable=False)


class GitHubInstallation(IdMixin, TimestampMixin, Base):
    __tablename__ = "github_installations"

    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    installation_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    account_login: Mapped[str] = mapped_column(String(255), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), default="User", nullable=False)
    account_id: Mapped[int | None] = mapped_column(BigInteger)  # GitHub's numeric id; logins can be renamed
    repository_selection: Mapped[str | None] = mapped_column(String(20))  # "all" | "selected"
    connected_by_id: Mapped[str | None] = mapped_column(String(32))  # Rover user who linked it (audit only)
    suspended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class RepositoryConnection(IdMixin, TimestampMixin, Base):
    __tablename__ = "repository_connections"
    __table_args__ = (Index("ix_repository_connections_installation_repo", "installation_id", "repo_full_name"),)

    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), unique=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)  # github_app | public_git
    installation_id: Mapped[str | None] = mapped_column(
        ForeignKey("github_installations.id", ondelete="SET NULL"), index=True
    )
    repo_full_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    clone_url: Mapped[str] = mapped_column(String(500), nullable=False)
    branch: Mapped[str] = mapped_column(String(255), default="main", nullable=False)

    service: Mapped[Service] = relationship(back_populates="repository")


class EnvironmentVariable(IdMixin, TimestampMixin, Base):
    __tablename__ = "environment_variables"
    __table_args__ = (UniqueConstraint("service_id", "key", name="uq_env_service_key"),)

    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(255), nullable=False)
    value_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Domain(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "domains"

    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    hostname: Mapped[str] = mapped_column(String(253), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="custom", nullable=False)  # generated | custom
    verification_token: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # pending | issued | failed | not_configured
    certificate_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)


class Region(TimestampMixin, Base):
    """A deployment region. Deployable only while a Rover worker for it is online."""

    __tablename__ = "regions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # stable internal id, e.g. centralindia
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    city: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    country: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), default="", nullable=False)
    group: Mapped[str] = mapped_column(String(32), default="Other", nullable=False)  # India | Asia Pacific | …
    provider: Mapped[str] = mapped_column(String(32), default="self-hosted", nullable=False)
    provider_region_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    recommended: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
