# Project suspend, resume and delete

Project Settings → **Danger zone** has two actions: a reversible **Suspend / Resume** and a permanent **Delete**.

## What suspension does

- Every running service in the project (status `live` or `failed`) has its existing container **stopped** with `docker stop`. The worker then runs `docker inspect` to confirm it is no longer running. Its Traefik route and any Quick Tunnel are removed, so the URL returns Traefik's 404.
- Nothing is deleted. Containers, images, volumes, configuration, environment variables, domains, deploy history and logs all stay.
- Services that were not running (`stopped`, never deployed) are recorded as they were and stay stopped.
- While a project is not `active`, deploys (manual, redeploy, rollback, git push), service start/stop/restart and new services are refused with a clear 409.

## Resume

- Only services that were running before the suspension are started (`docker start` of the same container, same image and configuration). Each one must pass its health check (`health_check_path` on its port, `HEALTH_CHECK_TIMEOUT_SECONDS`) before its route comes back and it is marked `live`.
- Services that were stopped before go back to `stopped`.
- If a service fails its health check, its container is stopped again and the service stays `suspended`, so a retry starts clean. The project becomes `resume_failed` and the page shows which service failed and why, with **Retry resume**.
- If the container no longer exists (removed by hand), the service is released as `failed` so it can be deployed again.

## State machine

```
active ─suspend─► suspending ─all verified─► suspended ─resume─► resuming ─all healthy─► active
                       └─some failed─► suspend_failed        └─some failed─► resume_failed
```

- The project reads **Suspended** or **Active** only after the worker has verified every service.
- **suspend_failed:** you can retry the suspension or resume the project. Services that could not be stopped are still running.
- **resume_failed:** retry the resume. Only the services still suspended are retried.

## How it is built

| Part | Where |
|---|---|
| Endpoints | `POST /api/projects/{id}/suspend`, `POST /api/projects/{id}/resume`, `GET /api/projects/{id}/lifecycle`, `DELETE /api/projects/{id}?confirm=<exact name>` ([routes/projects.py](../backend/app/api/routes/projects.py)) |
| Control plane | [services/project_lifecycle.py](../backend/app/services/project_lifecycle.py): state machine, compare-and-set claim, per-service items, finalize |
| Worker | `project_service_operation` job, one per service on its own region's queue ([workers/pipeline.py](../backend/app/workers/pipeline.py)) |
| Data | Migration `0006`: `projects.lifecycle_status`, `suspended_at`, `lifecycle_operation_id`; `services.status_before_suspend`; `project_operations` and `project_operation_items` |
| UI | [features/project/ProjectLifecycle.tsx](../frontend/src/features/project/ProjectLifecycle.tsx) |

**Safety rules**

- **Permissions.** Suspend, resume and delete need the `admin` role in the project's organization. Other organizations get 404.
- **Idempotent.** Suspending a suspended or suspending project returns the existing operation. Resuming an active project is a no-op.
- **Concurrency.** The status change is a single `UPDATE … WHERE lifecycle_status IN (...)`. Of two simultaneous requests, exactly one starts an operation; the other gets 409. Suspend and resume are also refused while any service in the project is deploying.
- **Failures.**
  - If no worker is online for a service's region, the request is refused with 503 and nothing changes.
  - If the queue refuses the hand-off, that service's item fails and its container keeps running.
  - An operation with no result after 15 minutes (worker crash, lost job, database error in the worker) is closed as failed, so the project can be retried.
- **Audit.** `project.suspend_requested`, `project.suspended`, `project.suspend_failed`, `project.resume_requested`, `project.resumed`, `project.resume_failed` and `project.deleted` are all recorded. Each service's log gets `==>` lines for its stop and start.

## Delete

- Requires typing the project's exact name. The API also checks it, through the `confirm` parameter.
- Refused while a suspend or resume is running.
- Refused while the project still has services. The error names them; services are never deleted as a side effect.
- Only the project row is soft-deleted. Other projects and their services are never touched.

## Limitations

- **Region queues.** Each service is handled by the worker for its own region. If a region's worker goes offline in the middle of an operation, that service's item fails after the 15-minute timeout.
- **Worker database failure.** If the worker's final database write fails after the container was already stopped, the service still says `live` until the runtime sweep sees the stopped container and marks it `failed`. The operation then times out as failed, and a retry or resume fixes both.
- **Partial suspension.** In `suspend_failed`, some services may already be suspended while others still run. Retrying finishes the job, or resuming restores everything.
