"""ARQ worker entrypoint (build plane + runtime agent).

Run on a worker host: ``arq app.workers.worker.WorkerSettings``. Blocking Docker/git work
runs in threads so cancellation checks and the runtime sweep keep flowing.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from arq import cron
from arq.connections import RedisSettings
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError

from app.core.config import get_settings
from app.services.regions import HEARTBEAT_TTL, heartbeat_key, queue_name
from app.workers import pipeline


async def build_and_deploy(ctx, job_id: str, deployment_id: str) -> str:
    return await asyncio.to_thread(pipeline.build_and_deploy, deployment_id, job_id)


async def _lifecycle(kind: str, job_id: str, service_id: str) -> str:
    return await asyncio.to_thread(pipeline.lifecycle, kind, service_id, job_id)


async def stop_service(ctx, job_id: str, service_id: str) -> str:
    return await _lifecycle("stop_service", job_id, service_id)


async def start_service(ctx, job_id: str, service_id: str) -> str:
    return await _lifecycle("start_service", job_id, service_id)


async def restart_service(ctx, job_id: str, service_id: str) -> str:
    return await _lifecycle("restart_service", job_id, service_id)


async def delete_service(ctx, job_id: str, service_id: str) -> str:
    return await _lifecycle("delete_service", job_id, service_id)


async def project_service_operation(ctx, job_id: str, item_id: str) -> str:
    """Suspend or resume one service for a project operation (job_id is the operation item id)."""
    return await asyncio.to_thread(pipeline.project_service_operation, item_id, job_id)


async def sync_routes(ctx, service_id: str) -> None:
    await asyncio.to_thread(pipeline.sync_routes, service_id)


async def runtime_sweep(ctx) -> None:
    await asyncio.to_thread(pipeline.runtime_sweep)


async def heartbeat(ctx) -> None:
    """Advertise this worker for its region; a region is deployable only while this key exists."""
    status = await asyncio.to_thread(pipeline.host_status)
    status.update(region=get_settings().region, at=datetime.now(timezone.utc).isoformat())
    await ctx["redis"].set(heartbeat_key(get_settings().region), json.dumps(status), ex=HEARTBEAT_TTL)


async def on_startup(ctx) -> None:
    await heartbeat(ctx)
    # After a reboot, tunnel containers come back with new URLs; record them.
    asyncio.get_running_loop().run_in_executor(None, pipeline.refresh_tunnels)
    # Deployments orphaned by a previous crash of this worker never finish on their own.
    asyncio.get_running_loop().run_in_executor(None, pipeline.fail_stale_deployments)
    # Re-apply routes for live services (platform domain / edge TLS mode may have changed).
    asyncio.get_running_loop().run_in_executor(None, pipeline.sync_all_routes)


async def reconcile(ctx) -> None:
    await asyncio.to_thread(pipeline.fail_stale_deployments)
    await asyncio.to_thread(pipeline.reconcile_deleted)
    await asyncio.to_thread(pipeline.refresh_tunnels)
    await asyncio.to_thread(pipeline.reattach_gateway)


async def housekeeping(ctx) -> None:
    """BuildKit cache unused for a week is removed (it grew to 12 GB on the dev laptop); optional DB retention."""
    await asyncio.to_thread(pipeline.prune_build_cache)
    await asyncio.to_thread(pipeline.prune_old_rows)  # no-op unless LOG/METRICS_RETENTION_DAYS are set
    await asyncio.to_thread(pipeline.prune_assistant_conversations)  # ASSISTANT_RETENTION_DAYS, default 90


class WorkerSettings:
    functions = [build_and_deploy, stop_service, start_service, restart_service, delete_service, sync_routes,
                 project_service_operation]
    cron_jobs = [
        cron(runtime_sweep, second={0, 30}, run_at_startup=False, unique=True),
        cron(reconcile, minute=set(range(0, 60, 10)), unique=True),
        cron(heartbeat, second={5, 35}, unique=False),
        cron(housekeeping, minute={17}, unique=True),
    ]
    on_startup = on_startup
    queue_name = queue_name(get_settings().region)  # this host only takes its own region's jobs
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    # A busy host (e.g. during a Next.js build) can make Docker's DNS or Redis answer slowly. ARQ exits on a
    # failed reconnect, which kills every job in flight, so ride out short hiccups instead (~1 minute).
    redis_settings.conn_timeout, redis_settings.conn_retries, redis_settings.conn_retry_delay = 10, 12, 5
    # ...and while running: redis-py retries each command with backoff instead of raising on the first timeout.
    redis_settings.retry_on_timeout = True
    redis_settings.retry_on_error = [RedisConnectionError, RedisTimeoutError, TimeoutError, OSError]
    redis_settings.retry = Retry(ExponentialBackoff(cap=10, base=1), 8)
    max_jobs = 4
    job_timeout = 3600
    max_tries = 1  # deployments are not blindly retried; users redeploy explicitly
