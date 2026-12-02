"""Live infrastructure status for the dashboard. Every value is measured when requested; anything that
cannot be measured is reported as unavailable with the reason, never guessed."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.models import User, WorkerJob

router = APIRouter(prefix="/api", tags=["infrastructure"])


def _database(db: Session) -> dict:
    s = get_settings()
    url = s.database_url
    started = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        latency = round((time.perf_counter() - started) * 1000, 1)
        try:
            version = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        except Exception:  # noqa: BLE001 - schema not created by Alembic (e.g. tests)
            db.rollback()
            version = None
        remote = url.startswith("libsql://") or (url.startswith("sqlite+libsql://") and ":///" not in url)
        return {"ok": True, "kind": "turso" if remote else "test",
                "host": url.split("://", 1)[-1].split("?")[0].split("/")[0] or None,
                "latency_ms": latency, "migration": version, "error": None}
    except Exception as exc:  # noqa: BLE001 - shown to the operator
        db.rollback()
        return {"ok": False, "kind": None, "host": None, "latency_ms": None, "migration": None, "error": str(exc)[:300]}


def _queue_and_workers() -> tuple[dict, list[dict]]:
    try:
        import redis

        r = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2, socket_connect_timeout=2)
        r.ping()
        workers = []
        for key in r.scan_iter(match="rover:worker:*", count=500):
            raw = r.get(key)
            parts = key.decode().split(":")
            try:
                data = json.loads(raw) if raw and raw.startswith(b"{") else {}
            except ValueError:
                data = {}
            data.update(region=parts[2], host=parts[3] if len(parts) > 3 else None,
                        seconds_left=r.ttl(key))
            workers.append(data)
        return {"ok": True, "error": None}, sorted(workers, key=lambda w: (w["region"], w.get("host") or ""))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"Redis unreachable: {str(exc)[:200]}"}, []


def _app_tunnel() -> dict:
    """The Rover app's own Quick Tunnel (docker compose profile "tunnel"), read from cloudflared metrics."""
    base = get_settings().tunnel_metrics_url.rstrip("/")
    try:
        resp = httpx.get(f"{base}/quicktunnel", timeout=2)
        host = resp.json().get("hostname") if resp.status_code == 200 else None
        return {"running": True, "url": f"https://{host}" if host else None,
                "error": None if host else "Tunnel is starting; no hostname yet"}
    except Exception:  # noqa: BLE001
        return {"running": False, "url": None, "error": "Not running (start it with scripts\\start-tunnel.ps1)"}


@router.get("/infrastructure")
def infrastructure(_user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings()
    queue, workers = _queue_and_workers()
    jobs = dict(db.execute(select(WorkerJob.status, func.count()).where(
        WorkerJob.status.in_(("enqueued", "running"))).group_by(WorkerJob.status)).all())
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": s.environment,
        "database": _database(db),
        "queue": queue,
        "workers": workers,
        "jobs": {"queued": jobs.get("enqueued", 0), "running": jobs.get("running", 0)},
        "app_tunnel": _app_tunnel(),
        "beta": {
            "signup_restricted": bool(s.signup_allowlist.strip()),
            "trusted_repos_only": s.repository_policy == "allowlist",
            "repository_policy": s.repository_policy,
            "service_tunnels": s.service_tunnels,
            "max_concurrent_builds": s.max_concurrent_builds,
            "build_timeout_seconds": s.build_timeout_seconds,
        },
    }
