"""Substrate-neutral description of a running workload.

Nothing here mentions Docker. A Docker container and a future Kubernetes Pod/Deployment are both
"runtimes"; Rover's own identifiers (service id, deployment id, runtime id) never depend on a container ID.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class RuntimeStatus(str, Enum):
    RUNNING = "running"        # process is up (health is reported separately)
    STARTING = "starting"      # created / restarting, not yet running
    STOPPED = "stopped"        # stopped on purpose or exited cleanly (exit code 0)
    CRASHED = "crashed"        # exited with a non-zero code, or OOM-killed
    MISSING = "missing"        # the substrate has no such runtime
    UNKNOWN = "unknown"        # the substrate could not be asked (daemon down, timeout)


@dataclass(frozen=True)
class ResourceLimits:
    """Configured limits (what the workload may use), not observed usage."""
    cpus: float | None = None
    memory_mb: int | None = None
    pids: int | None = None


@dataclass(frozen=True)
class HealthCheck:
    path: str = "/"
    port: int = 10000
    timeout_seconds: int = 120


@dataclass(frozen=True)
class RuntimeSpec:
    """Everything needed to (re)create one runtime of a service deployment."""
    runtime_id: str                    # Rover's name for the runtime (stable, substrate independent)
    service_slug: str
    image_ref: str
    env: dict[str, str] = field(default_factory=dict)
    port: int = 10000
    limits: ResourceLimits = ResourceLimits()
    health: HealthCheck = HealthCheck()
    labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RuntimeState:
    """Observed state, read from the substrate at call time."""
    runtime_id: str
    status: RuntimeStatus
    exit_code: int | None = None
    restart_count: int | None = None
    oom_killed: bool = False
    detail: str | None = None

    @property
    def is_running(self) -> bool:
        return self.status is RuntimeStatus.RUNNING


@dataclass(frozen=True)
class RuntimeHealth:
    healthy: bool
    detail: str


@dataclass(frozen=True)
class RuntimeResources:
    """Observed usage. ``None`` means not measured; never an estimate presented as a measurement."""
    cpu_percent: float | None
    memory_bytes: int | None
    memory_limit_bytes: int | None
