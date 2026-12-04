from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,254}$")
RESERVED_ENV = {"PORT", "ROVER_SERVICE", "ROVER_DEPLOYMENT_ID"}


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class ProjectOut(BaseModel):
    id: str
    organization_id: str
    name: str
    description: str
    service_count: int
    # active | suspending | suspended | resuming | suspend_failed | resume_failed
    lifecycle_status: str = "active"
    suspended_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class EnvVarIn(BaseModel):
    key: str
    value: str = Field(max_length=32_768)
    is_secret: bool = True

    @field_validator("key")
    @classmethod
    def valid_key(cls, v: str) -> str:
        if not ENV_KEY_RE.match(v):
            raise ValueError("Use letters, digits and underscores; must not start with a digit")
        if v.upper() in RESERVED_ENV:
            raise ValueError(f"{v} is set by Rover")
        return v

    @field_validator("value")
    @classmethod
    def single_line(cls, v: str) -> str:
        if "\n" in v or "\x00" in v:
            raise ValueError("Multi-line values are not supported yet")
        return v


class EnvVarOut(BaseModel):
    id: str
    key: str
    is_secret: bool
    # Only non-secret values are ever returned. Secrets are write-only.
    value: str | None
    updated_at: datetime


class SourceIn(BaseModel):
    type: Literal["public_git", "github_app"]
    repo_url: str | None = Field(default=None, max_length=500)
    installation_id: str | None = None
    repo_full_name: str | None = Field(default=None, max_length=255)
    branch: str = Field(default="main", min_length=1, max_length=255)


Runtime = Literal["auto", "node", "python", "go", "rust", "java", "docker"]
# Config fields that detection can suggest; the user overriding one pins it.
OverridableField = Literal["runtime", "root_directory", "build_command", "start_command", "publish_directory", "port"]


class ServiceConfigIn(BaseModel):
    runtime: Runtime = "auto"
    root_directory: str = Field(default="", max_length=255)
    build_command: str = Field(default="", max_length=2000)
    start_command: str = Field(default="", max_length=2000)
    publish_directory: str = Field(default="", max_length=255)
    dockerfile_path: str = Field(default="Dockerfile", max_length=255)
    port: int = Field(default=10000, ge=1, le=65535)
    health_check_path: str = Field(default="/", max_length=255)

    @field_validator("build_command", "start_command")
    @classmethod
    def one_line(cls, v: str) -> str:
        if "\n" in v or "\r" in v:
            raise ValueError("Commands must be a single line (use && to chain)")
        return v.strip()

    @field_validator("root_directory", "publish_directory", "dockerfile_path")
    @classmethod
    def relative_path(cls, v: str) -> str:
        v = v.strip().strip("/")
        if ".." in v.split("/") or v.startswith("~") or "\\" in v:
            raise ValueError("Path must stay inside the repository")
        return v

    @field_validator("health_check_path")
    @classmethod
    def http_path(cls, v: str) -> str:
        if not v.startswith("/") or " " in v:
            raise ValueError("Health check path must start with /")
        return v


class ServiceCreate(ServiceConfigIn):
    project_id: str
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["web_service"] = "web_service"  # every service runs as a server; no static sites
    region: str = Field(default="local", min_length=1, max_length=32)
    instance_type: str = Field(default="free", max_length=32)
    auto_deploy: bool = True
    source: SourceIn
    env_vars: list[EnvVarIn] = Field(default_factory=list, max_length=200)
    deploy_now: bool = True
    commit_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,40}$")
    # Fields the user changed from the suggestion. None = every non-default value counts as an override.
    overridden_fields: list[OverridableField] | None = None


class ServicePatch(ServiceConfigIn):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    auto_deploy: bool | None = None
    branch: str | None = Field(default=None, min_length=1, max_length=255)
    # Inherit defaults from ServiceConfigIn, but every field is optional on patch.
    runtime: Runtime | None = None  # type: ignore[assignment]
    root_directory: str | None = None  # type: ignore[assignment]
    build_command: str | None = None  # type: ignore[assignment]
    start_command: str | None = None  # type: ignore[assignment]
    publish_directory: str | None = None  # type: ignore[assignment]
    dockerfile_path: str | None = None  # type: ignore[assignment]
    port: int | None = Field(default=None, ge=1, le=65535)  # type: ignore[assignment]
    health_check_path: str | None = None  # type: ignore[assignment]
    # None = every config field set in this request becomes an override.
    overridden_fields: list[OverridableField] | None = None


class ApplySuggestionIn(BaseModel):
    fields: list[OverridableField] = Field(min_length=1)


class DeployIn(BaseModel):
    commit_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,40}$")
    clear_cache: bool = False


class DomainIn(BaseModel):
    hostname: str = Field(min_length=4, max_length=253)

    @field_validator("hostname")
    @classmethod
    def normalize(cls, v: str) -> str:
        v = v.strip().lower().rstrip(".")
        if not re.fullmatch(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", v):
            raise ValueError("Enter a valid domain name, e.g. app.example.com")
        return v


class EntitlementPatch(BaseModel):
    values: dict[str, int]


class PlanPatch(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=500)
    price_cents_monthly: int | None = Field(default=None, ge=0)
    is_available: bool | None = None
    is_public: bool | None = None
