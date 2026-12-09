from __future__ import annotations

import asyncio
import os
import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.api.routes import admin_users, assistant, auth, contact, git, github, infrastructure, platform, projects, regions, services
from app.core.config import get_settings
from app.core.db import SessionLocal, engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_EXEMPT = {"/api/github/webhook"}
CHECK_TTL = 3.0  # seconds a health/status result is reused
# Never shed these: Docker's health check and the public status page must keep answering under load.
SHED_EXEMPT = {"/api/health", "/api/status"}


class LoadShedMiddleware:
    """Answer 503 at once when this process already has `limit` requests in flight.

    Without a bound, requests beyond what Turso can serve (~150 queries/s from this machine, measured
    2026-12-04) queued without limit: every request then waited past the client's timeout, memory grew,
    and the backlog was still being worked through minutes after the clients gave up. Shedding the excess
    keeps the requests that are accepted fast. Pure ASGI (no BaseHTTPMiddleware): one counter, no copies.
    The event loop is single-threaded, so the counter needs no lock."""

    def __init__(self, app, limit: int):
        self.app = app
        self.limit = limit
        self.inflight = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in SHED_EXEMPT:
            return await self.app(scope, receive, send)
        if self.inflight >= self.limit:
            body = b'{"detail":"Rover is busy. Please retry in a moment."}'
            await send({"type": "http.response.start", "status": 503,
                        "headers": [(b"content-type", b"application/json"), (b"retry-after", b"2"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        self.inflight += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.inflight -= 1


# Request bodies: the API answers JSON of a few KB (env values are capped at 32 KB each). GitHub caps webhook
# payloads at 25 MB. api.<domain> reaches uvicorn directly (no nginx client_max_body_size in front), so the
# limit must live here; without it an anonymous client could make the API buffer ~100 MB per request.
MAX_BODY_BYTES = int(os.environ.get("ROVER_MAX_BODY_BYTES", str(1024 * 1024)))
BODY_LIMITS = {"/api/github/webhook": 25 * 1024 * 1024}


class BodyLimitMiddleware:
    """413 for bodies over the limit: up front from Content-Length, or while streaming (chunked uploads).
    Pure ASGI, so the body is never buffered here."""

    def __init__(self, app):
        self.app = app

    @staticmethod
    async def _reject(send) -> None:
        body = b'{"detail":"Request body too large"}'
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = BODY_LIMITS.get(scope["path"], MAX_BODY_BYTES)
        declared = next((v for k, v in scope.get("headers", []) if k == b"content-length"), None)
        if declared is not None:
            try:
                too_big = int(declared) > limit
            except ValueError:
                too_big = True
            if too_big:
                return await self._reject(send)
        state = {"seen": 0, "started": False, "rejected": False}

        async def limited_receive():
            if state["rejected"]:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                state["seen"] += len(message.get("body", b""))
                if state["seen"] > limit:
                    # Answer now and tell the app the client went away, so it stops reading. Raising here
                    # would be caught by FastAPI's body parser and turned into a misleading 400.
                    state["rejected"] = True
                    if not state["started"]:
                        state["started"] = True
                        await self._reject(send)
                    return {"type": "http.disconnect"}
            return message

        async def tracked_send(message):
            if state["rejected"]:
                return  # the 413 already went out
            if message["type"] == "http.response.start":
                state["started"] = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except Exception:
            if not state["rejected"]:
                raise


def _report_database_source() -> None:
    """Say which database this process uses, and warn when the shell overrides backend/.env.
    Shell variables win over .env, so a stale DATABASE_URL or ROVER_DISABLE_DOTENV in a terminal
    silently points the server at another database (e.g. an old local rover.db)."""
    import os
    from pathlib import Path

    log = logging.getLogger("rover")
    url = get_settings().database_url
    shown = f"local SQLite file {url.split(':///', 1)[-1]}" if url.startswith("sqlite") else url.split("@")[-1].split("?")[0]
    log.info("Database: %s", shown)
    if os.environ.get("ROVER_DISABLE_DOTENV") == "1":
        log.warning("ROVER_DISABLE_DOTENV=1 is set in this shell, so backend/.env is IGNORED (that variable is for tests). "
                    "Unset it and restart: PowerShell `Remove-Item Env:ROVER_DISABLE_DOTENV`, bash `unset ROVER_DISABLE_DOTENV`.")
        return
    env_file = Path(__file__).resolve().parents[1] / ".env"
    file_url = None
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("DATABASE_URL="):
                file_url = line.split("=", 1)[1].strip().strip("'\"")
    if os.environ.get("DATABASE_URL") and file_url and os.environ["DATABASE_URL"] != file_url:
        log.warning("DATABASE_URL from this shell overrides backend/.env, so the server is NOT using the database in .env. "
                    "Unset it and restart: PowerShell `Remove-Item Env:DATABASE_URL`, bash `unset DATABASE_URL`.")


def run_startup_tasks(seed_in_background: bool) -> None:
    """Apply pending migrations (when ROVER_MIGRATE_ON_START=1) and refresh seeded plans/regions.
    With several API processes this runs ONCE, before they start (python -m app.prestart), so two
    processes never migrate at the same time; the processes then skip it (ROVER_STARTUP_DONE=1)."""
    from app.services.quotas import seed_plans

    import os

    log = logging.getLogger("rover")
    migrated = False
    try:
        from pathlib import Path

        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory

        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
        head = ScriptDirectory.from_config(cfg).get_current_head()
        with engine.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
        if current != head:
            if os.environ.get("ROVER_MIGRATE_ON_START") == "1":
                # One connection, one process: much faster than a separate `alembic upgrade head` on every start,
                # and it only does work when the schema is actually behind.
                from alembic import command

                log.info("Applying database migrations %s -> %s", current, head)
                command.upgrade(cfg, "head")
                migrated = True
            else:
                log.error("Database is at migration %s but the code needs %s. Run: alembic upgrade head", current, head)
    except Exception as exc:  # never block startup on the check itself
        log.warning("Could not check or apply database migrations: %s", exc)

    def seed() -> None:
        try:
            with SessionLocal() as db:
                seed_plans(db)
                from app.services.regions import seed_regions

                seed_regions(db)
                db.commit()
        except Exception as exc:  # tables missing: migrations not applied yet
            log.warning("Plan seeding skipped (%s). Run `alembic upgrade head`.", exc)

    if migrated or not seed_in_background or os.environ.get("ROVER_ENV") == "test":
        seed()  # fresh or changed schema: make sure plans/regions exist before serving
    else:
        # Plans and regions already exist; refreshing them is idempotent and must not delay start-up.
        asyncio.get_running_loop().run_in_executor(None, seed)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    import os

    log = logging.getLogger("rover")
    _report_database_source()
    s = get_settings()
    if s.trusted_repos.strip() and s.repository_policy != "allowlist":
        log.info("TRUSTED_REPOS is set but REPOSITORY_POLICY=authorized, so it is not enforced: users can deploy "
                 "public Git URLs and repositories their own GitHub App installation grants. "
                 "Set REPOSITORY_POLICY=allowlist to restrict builds to TRUSTED_REPOS.")
    if os.environ.get("ROVER_STARTUP_DONE") != "1":
        run_startup_tasks(seed_in_background=True)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    if s.is_production and s.secret_key.startswith("dev-"):
        raise RuntimeError("Set ROVER_SECRET_KEY in production")
    if s.is_production and not (s.cookie_secure and s.enforce_https):
        logging.getLogger("rover").warning("Production without COOKIE_SECURE=true and ENFORCE_HTTPS=true is insecure")
    app = FastAPI(title="Rover API", version="0.1.0", lifespan=lifespan,
                  docs_url=None, openapi_url="/api/openapi.json", redoc_url=None)

    @app.get("/api/docs", include_in_schema=False)
    def api_docs():
        from fastapi.openapi.docs import get_swagger_ui_html

        return get_swagger_ui_html(openapi_url="/api/openapi.json", title="Rover API · Docs",
                                   swagger_favicon_url="/favicon.svg")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["Content-Type", "X-Rover-Client"])

    @app.middleware("http")
    async def csrf_and_headers(request: Request, call_next):
        if s.enforce_https:
            proto = request.headers.get("x-forwarded-proto", request.url.scheme)
            if proto == "http" and request.url.path != "/api/health":
                return RedirectResponse(str(request.url.replace(scheme="https")), status_code=308)
        # Session cookies are SameSite=Lax; state-changing requests must also carry a custom
        # header, which browsers only allow cross-origin after a CORS preflight we do not grant.
        if (request.method not in SAFE_METHODS and request.url.path.startswith("/api/")
                and request.url.path not in CSRF_EXEMPT and request.headers.get("x-rover-client") != "web"):
            return JSONResponse({"detail": "Missing X-Rover-Client header"}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if s.enforce_https:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    for r in (auth.router, contact.router, regions.router, projects.router, services.router, platform.router, github.router, git.router, infrastructure.router, admin_users.router, assistant.router):
        app.include_router(r)

    # Added last, so it is the outermost layer: a shed request costs no other middleware work.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(LoadShedMiddleware, limit=int(os.environ.get("ROVER_MAX_INFLIGHT", "150")))

    @app.exception_handler(PoolTimeout)
    async def db_busy(_request: Request, _exc: PoolTimeout):
        # Every database connection stayed busy for ROVER_DB_POOL_TIMEOUT seconds: overloaded, not broken.
        return JSONResponse({"detail": "Rover is busy. Please retry in a moment."}, status_code=503,
                            headers={"Retry-After": "2"})

    # /api/health and /api/status are public and unauthenticated. Each check costs a Turso round trip and a
    # Redis ping, so the result is shared for CHECK_TTL seconds: a flood of anonymous requests turns into at
    # most one database query per TTL instead of one per request (and never into new Redis connections).
    check_lock = threading.Lock()
    check_cache: dict = {"at": float("-inf"), "checks": None}
    shared: dict = {}

    def _redis():
        if "c" not in shared:
            import redis

            shared["c"] = redis.Redis.from_url(s.redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
        return shared["c"]

    def _run_checks() -> dict[str, str]:
        checks = {"database": "ok"}
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            checks["database"] = "unavailable"
        try:
            _redis().ping()
            checks["queue"] = "ok"
        except Exception:
            checks["queue"] = "unavailable"
        return checks

    def _refresh() -> dict[str, str]:
        with check_lock:  # also guards callers outside the event loop
            if time.monotonic() - check_cache["at"] >= CHECK_TTL:
                check_cache["checks"] = _run_checks()
                check_cache["at"] = time.monotonic()
            return check_cache["checks"]

    async def _checks() -> dict[str, str]:
        # Fresh result: answered on the event loop, no worker thread. Stale: one request runs the blocking
        # checks in the thread pool while the others await the asyncio lock (holding no thread) and reuse it.
        if time.monotonic() - check_cache["at"] < CHECK_TTL:
            return check_cache["checks"]
        if "async_lock" not in shared:
            shared["async_lock"] = asyncio.Lock()
        async with shared["async_lock"]:
            if time.monotonic() - check_cache["at"] < CHECK_TTL:
                return check_cache["checks"]
            return await run_in_threadpool(_refresh)

    @app.get("/api/status", tags=["system"])
    async def status_page():
        """Same checks as /api/health, always 200, for the public status page."""
        checks = await _checks()
        return {"status": "ok" if all(v == "ok" for v in checks.values()) else "degraded", "checks": checks}

    @app.get("/api/health", tags=["system"])
    async def health():
        checks = await _checks()
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse({"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)

    @app.get("/api/config", tags=["system"])
    async def public_config():  # settings only: runs on the event loop, never queues for a worker thread
        return {"deployment_base_domain": s.deployment_base_domain, "url_scheme": s.deployment_url_scheme,
                "github_app_configured": s.github_configured, "email_backend": s.email_backend,
                "custom_domain_target": s.custom_domain_target or None}

    return app


app = create_app()
