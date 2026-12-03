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


class WorkerSettings:
    functions = [build_and_deploy, stop_service, start_service, restart_service, delete_service, sync_routes,
                 project_service_operation]
    cron_jobs = [
        cron(runtime_sweep, second={0, 30}, run_at_startup=False, unique=True),
        cron(reconcile, minute=set(range(0, 60, 10)), unique=True),
        cron(heartbeat, second={5, 35}, unique=False),
    ]
    on_startup = on_startup
    queue_name = queue_name(get_settings().region)  # this host only takes its own region's jobs
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 3600
    max_tries = 1  # deployments are not blindly retried; users redeploy explicitly
