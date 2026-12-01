"""Control plane -> build/runtime plane handoff. The API only enqueues; it never builds or runs."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from app.core.config import get_settings


class QueueUnavailable(RuntimeError):
    pass


async def _enqueue_async(job: str, kwargs: dict, queue: str) -> None:
    from arq import create_pool
    from arq.connections import RedisSettings

    pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url), retry=0)
    try:
        await pool.enqueue_job(job, _queue_name=queue, **kwargs)
    finally:
        await pool.aclose()


def _default_enqueue(job: str, region: str = "local", **kwargs) -> None:
    from app.services.regions import queue_name

    queue = queue_name(region)  # only workers serving this region consume it
    # Own thread + own loop: safe from both sync routes and async routes (running loop).
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(lambda: asyncio.run(asyncio.wait_for(_enqueue_async(job, kwargs, queue), timeout=5))).result()
    except Exception as exc:  # connection refused, timeout, ...
        raise QueueUnavailable(f"Job queue unavailable ({type(exc).__name__})") from exc


# Swappable for tests (records jobs instead of talking to Redis).
ENQUEUE: Callable[..., None] = _default_enqueue


def enqueue(job: str, *, region: str, **kwargs) -> None:
    """Send a job to the build/runtime plane of one region."""
    ENQUEUE(job, region=region, **kwargs)
