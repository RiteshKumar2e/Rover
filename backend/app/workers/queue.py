"""Control plane -> build/runtime plane handoff. The API only enqueues; it never builds or runs."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from app.core.config import get_settings


class QueueUnavailable(RuntimeError):
    pass


def redis_endpoint() -> str:
    """host:port of the job queue, for error messages (never includes credentials)."""
    from urllib.parse import urlsplit

    parts = urlsplit(get_settings().redis_url)
    return f"{parts.hostname}:{parts.port or 6379}"


async def _enqueue_async(job: str, kwargs: dict, queue: str, job_id: str | None) -> None:
    from arq import create_pool
    from arq.connections import RedisSettings

    settings = RedisSettings.from_dsn(get_settings().redis_url)
    settings.conn_timeout, settings.conn_retries = 3, 1  # fail in seconds, with one retry for a blip
    pool = await create_pool(settings, retry=0)
    try:
        # The WorkerJob id doubles as arq's job id: a resubmission of the same job is ignored by Redis
        # instead of creating a second active build. ``None`` means it is already queued (accepted).
        await pool.enqueue_job(job, _queue_name=queue, _job_id=job_id, **kwargs)
    finally:
        await pool.aclose()


def _default_enqueue(job: str, region: str = "local", **kwargs) -> None:
    from app.services.regions import queue_name

    queue = queue_name(region)  # only workers serving this region consume it
    # Own thread + own loop: safe from both sync routes and async routes (running loop).
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(lambda: asyncio.run(asyncio.wait_for(
                _enqueue_async(job, kwargs, queue, kwargs.get("job_id")), timeout=12))).result()
    except Exception as exc:  # connection refused, timeout, auth error, ...
        detail = str(exc).strip()
        reason = type(exc).__name__ + (f": {detail[:200]}" if detail else "")
        raise QueueUnavailable(f"job queue at {redis_endpoint()} did not accept the job ({reason})") from exc


# Swappable for tests (records jobs instead of talking to Redis).
ENQUEUE: Callable[..., None] = _default_enqueue


def enqueue(job: str, *, region: str, **kwargs) -> None:
    """Send a job to the build/runtime plane of one region."""
    ENQUEUE(job, region=region, **kwargs)
