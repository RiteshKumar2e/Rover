"""Docker runtime adapter: reports what Docker observed, never what a command's exit code implied."""
import pytest

from rover_engine.runtime import (DockerRuntimeAdapter, ResourceLimits, RuntimeOperationError, RuntimeSpec,
                                  RuntimeStatus)
from rover_engine.runtime.docker_adapter import state_from_docker


class FakeEngine:
    """Containers keyed by name; behaviour toggles simulate a daemon that ignores or fails commands."""

    def __init__(self):
        self.c: dict[str, dict] = {}
        self.ignore_stop = False
        self.crash_on_start = False
        self.calls: list[tuple] = []

    def _set(self, name, running, code=0, status=None, oom=False):
        self.c[name] = {"Status": status or ("running" if running else "exited"), "Running": running,
                        "ExitCode": code, "OOMKilled": oom, "RestartCount": self.c.get(name, {}).get("RestartCount", 0)}

    def inspect_state(self, name):
        return dict(self.c[name]) if name in self.c else None

    def run_container(self, *, name, image_ref, env, service_slug, profile, labels, on_line):
        self.calls.append(("run", name, profile.limits.memory_mb, profile.limits.cpu_millicores))
        self._set(name, not self.crash_on_start, 1 if self.crash_on_start else 0)
        return "cid"

    def start_container(self, name):
        self.calls.append(("start", name))
        if name in self.c:
            self._set(name, not self.crash_on_start, 1 if self.crash_on_start else 0)
        return True  # docker start "succeeds" even when the app dies a moment later

    def stop_container(self, name):
        self.calls.append(("stop", name))
        if name in self.c and not self.ignore_stop:
            self._set(name, False, 143)

    def restart_container(self, name):
        self.calls.append(("restart", name))
        self._set(name, not self.crash_on_start, 1 if self.crash_on_start else 0)
        return True

    def remove_container(self, name):
        self.calls.append(("rm", name))
        self.c.pop(name, None)

    def logs_since(self, name, since, on_line):
        on_line("hello")

    def stats(self, name):
        return None


@pytest.fixture
def rt():
    eng = FakeEngine()
    return eng, DockerRuntimeAdapter(eng, settle_seconds=0.05, poll_interval=0.01)


def test_state_mapping():
    assert state_from_docker("a", None).status is RuntimeStatus.MISSING
    assert state_from_docker("a", {"Status": "running", "Running": True}).is_running
    assert state_from_docker("a", {"Status": "exited", "Running": False, "ExitCode": 143}).status is RuntimeStatus.STOPPED
    crashed = state_from_docker("a", {"Status": "exited", "Running": False, "ExitCode": 1})
    assert crashed.status is RuntimeStatus.CRASHED and "code 1" in crashed.detail
    oom = state_from_docker("a", {"Status": "exited", "Running": False, "ExitCode": 137, "OOMKilled": True})
    assert oom.status is RuntimeStatus.CRASHED and oom.oom_killed
    assert state_from_docker("a", {"Status": "restarting", "Running": True}).status is RuntimeStatus.STARTING


def test_create_applies_limits_and_reports_observed_state(rt):
    eng, a = rt
    st = a.create_runtime(RuntimeSpec(runtime_id="web-1", service_slug="web", image_ref="img",
                                      limits=ResourceLimits(cpus=0.25, memory_mb=256)), on_line=print)
    assert st.is_running and ("run", "web-1", 256, 250) in eng.calls


def test_stop_is_verified_with_docker(rt):
    eng, a = rt
    eng._set("web-1", True)
    assert a.stop_runtime("web-1").status is RuntimeStatus.STOPPED
    eng._set("web-1", True)
    eng.ignore_stop = True  # daemon accepted the command but the container kept running
    with pytest.raises(RuntimeOperationError) as err:
        a.stop_runtime("web-1")
    assert err.value.state.is_running


def test_stop_of_missing_or_stopped_runtime_is_a_no_op(rt):
    eng, a = rt
    assert a.stop_runtime("ghost").status is RuntimeStatus.MISSING
    eng._set("web-1", False, 0)
    assert a.stop_runtime("web-1").status is RuntimeStatus.STOPPED and ("stop", "web-1") not in eng.calls


def test_start_detects_a_crash_after_docker_start_succeeds(rt):
    eng, a = rt
    eng._set("web-1", False, 143)
    eng.crash_on_start = True
    with pytest.raises(RuntimeOperationError) as err:
        a.start_runtime("web-1")
    assert err.value.state.status is RuntimeStatus.CRASHED
    with pytest.raises(RuntimeOperationError):
        a.start_runtime("ghost")  # nothing to start: redeploy instead


def test_restart_and_delete(rt):
    eng, a = rt
    eng._set("web-1", True)
    assert a.restart_runtime("web-1").is_running
    assert a.delete_runtime("web-1").status is RuntimeStatus.MISSING


def test_health_of_stopped_runtime_is_unhealthy_without_a_probe(rt):
    eng, a = rt
    eng._set("web-1", False, 1)
    h = a.get_runtime_health("web-1", "http://127.0.0.1:9/never")
    assert h.healthy is False and "code 1" in h.detail
    assert a.get_runtime_resources("web-1") is None  # not measured is reported as such


def test_health_probe_does_not_follow_redirects():
    """Audit F5: a 302 to an internal address must not make the worker request that address."""
    import http.server
    import threading

    from rover_engine.runtime.docker_adapter import probe_http

    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(302 if self.path == "/health" else 200)
            self.send_header("Location", f"http://127.0.0.1:{srv.server_port}/internal")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        ok, detail = probe_http(f"http://127.0.0.1:{srv.server_port}/health")
    finally:
        srv.shutdown()
    assert (ok, detail) == (True, "HTTP 302") and hits == ["/health"]
