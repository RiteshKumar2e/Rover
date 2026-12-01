"""Control plane -> worker hand-off: queue address resolution, honest errors, failure stages.
See docs/DEPLOYMENT_HANDOFF_ROOT_CAUSE.md."""
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.services.serializers import failure_stage
from app.workers import queue


@pytest.mark.parametrize("url, host", [
    ("redis://localhost:6379/0", "127.0.0.1"),
    ("redis://:pw@localhost:6379/0", "127.0.0.1"),
    ("redis://redis:6379/0", "redis"),          # docker compose service name is left alone
    ("redis://127.0.0.1:6380/1", "127.0.0.1"),
])
def test_localhost_redis_is_pinned_to_ipv4(url, host):
    # On Windows "localhost" resolves to ::1 first; Docker publishes Redis on IPv4 only and the refused
    # ::1 connect outlasts arq's connect timeout, which made every hand-off time out.
    s = Settings(REDIS_URL=url, REDIS_PASSWORD="")
    from urllib.parse import urlsplit
    assert urlsplit(s.redis_url).hostname == host


def test_password_is_kept_and_never_in_error_text(monkeypatch):
    s = Settings(REDIS_URL="redis://localhost:6379/0", REDIS_PASSWORD="s3cret-value")
    assert "s3cret-value" in s.redis_url and "127.0.0.1" in s.redis_url
    monkeypatch.setattr(queue, "get_settings", lambda: s)
    assert queue.redis_endpoint() == "127.0.0.1:6379"


def test_real_enqueue_to_unreachable_queue_raises_with_cause():
    # conftest points REDIS_URL at 127.0.0.1:1, where nothing listens.
    with pytest.raises(queue.QueueUnavailable) as err:
        queue._default_enqueue("build_and_deploy", region="local", job_id="j1", deployment_id="d1")
    text = str(err.value)
    assert "127.0.0.1:1" in text and "did not accept the job" in text
    assert "(" in text and ")" in text  # carries the underlying exception type


def _dep(**kw):
    base = dict(status="failed", started_at=None, build_status="skipped", image_ref=None)
    base.update(kw)
    return SimpleNamespace(**base)


def test_failure_stage_distinguishes_handoff_build_and_deploy():
    now = object()
    assert failure_stage(_dep()) == "handoff"
    assert failure_stage(_dep(started_at=now, build_status="failed")) == "build"
    assert failure_stage(_dep(started_at=now, build_status="succeeded", image_ref="img")) == "deploy"
    assert failure_stage(_dep(started_at=now, build_status="skipped", image_ref="img")) == "deploy"  # rollback
    assert failure_stage(_dep(started_at=now, build_status="pending")) == "build"
    assert failure_stage(_dep(status="live", started_at=now)) is None


def test_turso_dialect_uses_a_queue_pool():
    # SingletonThreadPool (the inherited default for URLs without a file) closes connections that other
    # request threads still hold; the libsql driver then panics and parallel API calls return 500.
    from sqlalchemy.engine import make_url
    from sqlalchemy.pool import QueuePool

    from app.core.libsql_dialect import SQLiteDialect_libsql

    for url in ("sqlite+libsql://rover-example.turso.io?secure=true", "sqlite+libsql:///tmp/x.db"):
        assert SQLiteDialect_libsql.get_pool_class(make_url(url)) is QueuePool
