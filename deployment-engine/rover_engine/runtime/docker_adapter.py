"""Docker implementation of the runtime contract, on top of the existing ``DockerEngine``.

Every state-changing call re-inspects the container and returns what Docker reports, so callers never
record "stopped" or "running" that Docker did not confirm.
"""
from __future__ import annotations

import dataclasses
import time
import urllib.error
import urllib.request

from rover_engine.orchestration.docker_runtime import DockerEngine
from rover_engine.runtime.manager import LineSink, RuntimeOperationError
from rover_engine.runtime.spec import (RuntimeHealth, RuntimeResources, RuntimeSpec, RuntimeState,
                                       RuntimeStatus)
from rover_engine.security.profile import HardeningProfile
from rover_engine.security.profile import ResourceLimits as DockerLimits


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Health probes never follow redirects: a customer app could otherwise point the worker (which sits on
    the control-plane network) at internal addresses and read the outcome from its deploy log."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


_PROBE = urllib.request.build_opener(_NoRedirect)


def probe_http(url: str, timeout: float = 5, host_header: str | None = None) -> tuple[bool, str]:
    """One HTTP GET; healthy = any answer below 500 (a 3xx proves the app is serving).
    ``host_header`` sends the service's public hostname instead of the container's."""
    headers = {"User-Agent": "rover-health", **({"Host": host_header} if host_header else {})}
    try:
        with _PROBE.open(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            return r.status < 500, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return e.code < 500, f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001 - refused while booting, timeout, DNS
        return False, type(e).__name__


def state_from_docker(runtime_id: str, data: dict | None) -> RuntimeState:
    """Map ``docker inspect .State`` to the neutral RuntimeState."""
    if data is None:
        return RuntimeState(runtime_id, RuntimeStatus.MISSING)
    status = str(data.get("Status") or "").lower()
    exit_code = data.get("ExitCode")
    oom = bool(data.get("OOMKilled"))
    restarts = data.get("RestartCount")
    if data.get("Running") and status not in ("restarting", "paused"):
        mapped = RuntimeStatus.RUNNING
    elif status in ("created", "restarting"):
        mapped = RuntimeStatus.STARTING
    elif status in ("exited", "dead"):
        mapped = RuntimeStatus.CRASHED if (oom or (exit_code not in (0, None) and exit_code != 143 and exit_code != 137)) \
            else RuntimeStatus.STOPPED
    elif status == "paused":
        mapped = RuntimeStatus.STOPPED
    else:
        mapped = RuntimeStatus.UNKNOWN
    detail = "out of memory (OOM-killed)" if oom else (f"exited with code {exit_code}" if mapped is RuntimeStatus.CRASHED else None)
    return RuntimeState(runtime_id, mapped, exit_code=exit_code, restart_count=restarts, oom_killed=oom, detail=detail)


class DockerRuntimeAdapter:
    """``RuntimeManager`` for a local Docker daemon. ``runtime_id`` is the container name Rover assigns."""

    def __init__(self, engine: DockerEngine, base_profile: HardeningProfile | None = None, *,
                 settle_seconds: float = 2.0, poll_interval: float = 0.5):
        self.engine = engine
        self.base_profile = base_profile or HardeningProfile()
        self.settle_seconds = settle_seconds
        self.poll_interval = poll_interval

    # ---- helpers ----------------------------------------------------------------------------------
    def _observe(self, runtime_id: str, want: set[RuntimeStatus]) -> RuntimeState:
        """Re-read until the runtime reaches a wanted status or ``settle_seconds`` pass; return the last read."""
        deadline = time.monotonic() + self.settle_seconds
        state = self.inspect_runtime(runtime_id)
        while state.status not in want and time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            state = self.inspect_runtime(runtime_id)
        return state

    # ---- contract ---------------------------------------------------------------------------------
    def inspect_runtime(self, runtime_id: str) -> RuntimeState:
        try:
            return state_from_docker(runtime_id, self.engine.inspect_state(runtime_id))
        except Exception as exc:  # noqa: BLE001 - daemon unreachable / malformed output
            return RuntimeState(runtime_id, RuntimeStatus.UNKNOWN, detail=str(exc)[:200])

    def create_runtime(self, spec: RuntimeSpec, *, on_line: LineSink) -> RuntimeState:
        lim = spec.limits
        profile = dataclasses.replace(self.base_profile, limits=DockerLimits(
            memory_mb=lim.memory_mb or self.base_profile.limits.memory_mb,
            cpu_millicores=int((lim.cpus * 1000) if lim.cpus else self.base_profile.limits.cpu_millicores),
            pids=lim.pids or self.base_profile.limits.pids))
        self.engine.run_container(name=spec.runtime_id, image_ref=spec.image_ref, env=spec.env,
                                  service_slug=spec.service_slug, profile=profile, labels=spec.labels, on_line=on_line)
        return self._observe(spec.runtime_id, {RuntimeStatus.RUNNING, RuntimeStatus.CRASHED})

    def start_runtime(self, runtime_id: str) -> RuntimeState:
        before = self.inspect_runtime(runtime_id)
        if before.status is RuntimeStatus.MISSING:
            raise RuntimeOperationError("The container no longer exists; redeploy the service", before)
        if before.is_running:
            return before
        self.engine.start_container(runtime_id)
        state = self._observe(runtime_id, {RuntimeStatus.RUNNING, RuntimeStatus.CRASHED})
        if not state.is_running:
            raise RuntimeOperationError(f"The service did not start ({state.detail or state.status.value})", state)
        return state

    def stop_runtime(self, runtime_id: str) -> RuntimeState:
        before = self.inspect_runtime(runtime_id)
        if before.status in (RuntimeStatus.MISSING, RuntimeStatus.STOPPED, RuntimeStatus.CRASHED):
            return before  # already not running: nothing to stop
        self.engine.stop_container(runtime_id)
        state = self._observe(runtime_id, {RuntimeStatus.STOPPED, RuntimeStatus.CRASHED, RuntimeStatus.MISSING})
        if state.is_running or state.status in (RuntimeStatus.STARTING, RuntimeStatus.UNKNOWN):
            raise RuntimeOperationError(f"Docker still reports the container as {state.status.value}", state)
        return state

    def restart_runtime(self, runtime_id: str) -> RuntimeState:
        before = self.inspect_runtime(runtime_id)
        if before.status is RuntimeStatus.MISSING:
            raise RuntimeOperationError("The container no longer exists; redeploy the service", before)
        self.engine.restart_container(runtime_id)
        state = self._observe(runtime_id, {RuntimeStatus.RUNNING, RuntimeStatus.CRASHED})
        if not state.is_running:
            raise RuntimeOperationError(f"The service did not come back ({state.detail or state.status.value})", state)
        return state

    def delete_runtime(self, runtime_id: str) -> RuntimeState:
        """Removes the container only. Named volumes are never removed here."""
        self.engine.remove_container(runtime_id)
        state = self._observe(runtime_id, {RuntimeStatus.MISSING})
        if state.status is not RuntimeStatus.MISSING:
            raise RuntimeOperationError(f"The container still exists ({state.status.value})", state)
        return state

    def get_runtime_logs(self, runtime_id: str, since: str | None, on_line: LineSink) -> None:
        self.engine.logs_since(runtime_id, since, on_line)

    def get_runtime_health(self, runtime_id: str, health_url: str | None) -> RuntimeHealth:
        state = self.inspect_runtime(runtime_id)
        if not state.is_running:
            return RuntimeHealth(False, state.detail or f"not running ({state.status.value})")
        if not health_url:
            return RuntimeHealth(True, "running (no HTTP health check configured)")
        return RuntimeHealth(*probe_http(health_url))

    def get_runtime_resources(self, runtime_id: str) -> RuntimeResources | None:
        st = self.engine.stats(runtime_id)
        if st is None:
            return None
        return RuntimeResources(cpu_percent=st.cpu_percent, memory_bytes=st.memory_bytes,
                                memory_limit_bytes=st.memory_limit_bytes)
