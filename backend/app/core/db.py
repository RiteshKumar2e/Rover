from __future__ import annotations

import os
import time

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

import app.core.libsql_dialect  # noqa: F401  (registers the sqlite+libsql dialect)
from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def resolve_database_url(url: str, auth_token: str = "") -> tuple[str, dict]:
    """Map DATABASE_URL to a SQLAlchemy URL plus driver connect_args.

    Supported:
      libsql://<db>-<org>.turso.io        Turso (official sqlalchemy-libsql dialect), token from TURSO_AUTH_TOKEN
      sqlite+libsql://<host>?secure=true  same, explicit dialect form
      sqlite+libsql:///path/to/file.db    local libSQL file (no server)
      sqlite:///path/to/file.db           plain SQLite (local development, tests)
      postgresql+psycopg://...            PostgreSQL
    The auth token is passed as a connect argument, never embedded in the URL or logged.
    """
    if url.startswith("libsql://"):
        host = url[len("libsql://"):].rstrip("/")
        sep = "&" if "?" in host else "?"
        url = f"sqlite+libsql://{host}{'' if 'secure=' in host else sep + 'secure=true'}"
    if url.startswith("sqlite+libsql://"):
        return url, ({"auth_token": auth_token} if auth_token else {})
    if url.startswith("sqlite"):
        return url, {"check_same_thread": False}
    return url, {}


def is_sqlite_family(url: str) -> bool:
    return url.startswith(("sqlite", "libsql"))


# A pooled Turso connection idle longer than this is pinged before reuse. Measured 2026-12-04: a connection
# idle 25 s was still usable, and pool_recycle retires every connection at 30 s anyway.
REMOTE_PING_AFTER_IDLE_SECONDS = 20.0


def make_engine(url: str, auth_token: str = "", autocommit: bool = False) -> Engine:
    sa_url, connect_args = resolve_database_url(url, auth_token)
    remote = sa_url.startswith("sqlite+libsql://") and not sa_url.startswith("sqlite+libsql:///")
    # pool_pre_ping costs a full network round trip on EVERY checkout. Against Turso that doubled the
    # time of each request (measured: SELECT 1 took 205 ms without it, 418 ms with it), so remote engines
    # ping only connections that sat idle (see _ping_if_idle); local files keep the cheap pre-ping.
    kwargs: dict = {"pool_pre_ping": not remote}
    if connect_args:
        kwargs["connect_args"] = connect_args
    if remote:
        # Remote Turso: the server closes idle streams, so never reuse a pooled connection for long.
        kwargs["pool_recycle"] = 30
        # Concurrent queries per process. Measured from inside the API container (2026-12-04): Turso
        # throughput tops out at ~150 queries/s around 40 concurrent queries for the WHOLE machine; 120
        # gave no more throughput and a 10 s p99. 15 per process x 3 API processes stays at that point.
        # A request that cannot get a connection within 10 s gets a 503 (see main.py), not a 30 s hang.
        kwargs["pool_size"] = int(os.environ.get("ROVER_DB_POOL_SIZE", "15"))
        kwargs["max_overflow"] = int(os.environ.get("ROVER_DB_MAX_OVERFLOW", "0"))
        kwargs["pool_timeout"] = float(os.environ.get("ROVER_DB_POOL_TIMEOUT", "10"))
    eng = create_engine(sa_url, **kwargs)

    if remote:
        @event.listens_for(eng, "checkin")
        def _mark_used(_dbapi_conn, record):
            record.info["rover_last_used"] = time.monotonic()

        @event.listens_for(eng, "checkout")
        def _ping_if_idle(dbapi_conn, record, _proxy):
            last = record.info.get("rover_last_used")
            if last is None or time.monotonic() - last < REMOTE_PING_AFTER_IDLE_SECONDS:
                return  # brand-new or recently used: known good, skip the round trip
            try:
                cur = dbapi_conn.cursor()
                cur.execute("SELECT 1")
                cur.close()
            except Exception as exc:  # noqa: BLE001
                # The pool discards this connection and checks out a fresh one (SQLAlchemy retries).
                raise DisconnectionError("idle Turso connection failed its ping") from exc

    @event.listens_for(eng, "handle_error")
    def _dropped_stream(ctx):  # a closed Turso connection must leave the pool, not be handed out again
        if is_disconnect_error(ctx.original_exception):
            ctx.is_disconnect = True

    if is_sqlite_family(url):
        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _):  # SQLite / libSQL enforce foreign keys per connection
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
            if autocommit:
                # Each statement commits on its own: no interactive transaction that Turso can abort as idle.
                inner = getattr(dbapi_conn, "_conn", dbapi_conn)
                try:
                    inner.autocommit = True  # libSQL driver
                except (AttributeError, TypeError):
                    inner.isolation_level = None  # stdlib sqlite3
    return eng


_s = get_settings()
# The worker runs in autocommit mode (ROVER_DB_AUTOCOMMIT=1): its writes are small status/log updates, and
# Turso aborts (or hands the write lock away from) an interactive transaction that goes quiet for a few
# seconds, which happens when a build saturates the CPU between two statements. One statement = one request.
engine = make_engine(_s.database_url, _s.turso_auth_token, autocommit=os.environ.get("ROVER_DB_AUTOCOMMIT") == "1")
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
# For high-volume, single-statement writes (build/deploy log lines). A batch of rows goes out as one
# multi-row INSERT, which is atomic on its own, in one round trip.
autocommit_engine = make_engine(_s.database_url, _s.turso_auth_token, autocommit=True)
AutocommitSession = sessionmaker(bind=autocommit_engine, autoflush=False, expire_on_commit=False)


_DISCONNECT_MARKERS = ("connection closed", "stream not found", "stream expired", "broken pipe",
                       "connection reset", "error sending request", "http error")


def is_disconnect_error(exc: BaseException | None) -> bool:
    """The connection's Turso stream is unusable: drop it from the pool so a retry gets a fresh one.
    An idle-aborted transaction counts too: the stream keeps failing every later statement otherwise."""
    text = str(exc or "").lower()
    return "hrana" in text and (any(m in text for m in _DISCONNECT_MARKERS) or "idle for too long" in text)


def is_transient_db_error(exc: BaseException) -> bool:
    """Turso aborted the transaction or dropped the connection. Safe to retry the whole unit of work."""
    text = str(exc)
    return ("idle for too long" in text or "SQLITE_BUSY" in text or "no transaction is active" in text
            or is_disconnect_error(exc))


def with_db_retry(fn, attempts: int = 3):
    """Run ``fn()`` (which opens its own session and commits) again on a transient Turso error."""
    import time as _time

    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            if i == attempts - 1 or not is_transient_db_error(exc):
                raise
            _time.sleep(0.3 * (i + 1))


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
