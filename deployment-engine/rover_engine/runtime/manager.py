"""The runtime-plane interface every substrate adapter implements."""
from __future__ import annotations

from typing import Callable, Protocol

from rover_engine.runtime.spec import RuntimeHealth, RuntimeResources, RuntimeSpec, RuntimeState

LineSink = Callable[[str], None]


class RuntimeOperationError(RuntimeError):
    """The substrate did not reach the requested state. ``state`` is what it actually observed."""

    def __init__(self, message: str, state: RuntimeState | None = None):
        super().__init__(message)
        self.state = state


class RuntimeManager(Protocol):
    """Contract for the runtime plane.

    Rules every implementation follows:
    * A method that changes state returns only after re-reading the substrate, and returns that observed
      state. It never reports success from the command's exit code alone.
    * Stopping or deleting a runtime never deletes persistent volumes; that is a separate, explicit act.
    * ``runtime_id`` is Rover's identifier. Substrate ids (container ID, Pod UID) are never required by callers.
    """

    def create_runtime(self, spec: RuntimeSpec, *, on_line: LineSink) -> RuntimeState: ...

    def start_runtime(self, runtime_id: str) -> RuntimeState: ...

    def stop_runtime(self, runtime_id: str) -> RuntimeState: ...

    def restart_runtime(self, runtime_id: str) -> RuntimeState: ...

    def delete_runtime(self, runtime_id: str) -> RuntimeState: ...

    def inspect_runtime(self, runtime_id: str) -> RuntimeState: ...

    def get_runtime_logs(self, runtime_id: str, since: str | None, on_line: LineSink) -> None: ...

    def get_runtime_health(self, runtime_id: str, health_url: str | None) -> RuntimeHealth: ...

    def get_runtime_resources(self, runtime_id: str) -> RuntimeResources | None: ...
