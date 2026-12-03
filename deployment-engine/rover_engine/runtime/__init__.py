"""Runtime plane contract.

Business logic (the worker pipeline) talks to a ``RuntimeManager``; only an adapter knows the substrate.
Today: ``DockerRuntimeAdapter`` (implemented). Future: a Kubernetes/K3s adapter (NOT implemented; see
docs/RUNTIME_ADAPTER.md for the mapping and migration plan).
"""
from rover_engine.runtime.docker_adapter import DockerRuntimeAdapter
from rover_engine.runtime.manager import RuntimeManager, RuntimeOperationError
from rover_engine.runtime.spec import (HealthCheck, ResourceLimits, RuntimeHealth, RuntimeResources, RuntimeSpec,
                                       RuntimeState, RuntimeStatus)

__all__ = ["DockerRuntimeAdapter", "RuntimeManager", "RuntimeOperationError", "HealthCheck", "ResourceLimits",
           "RuntimeHealth", "RuntimeResources", "RuntimeSpec", "RuntimeState", "RuntimeStatus"]
