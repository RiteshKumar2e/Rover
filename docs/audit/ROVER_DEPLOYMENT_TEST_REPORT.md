# Rover deployment test report (2026-12-09)

Automated tests run the real pipeline code (`pipeline.build_and_deploy`) against a scripted Docker CLI and a
throwaway libSQL database. They are **not** builds on real Docker. Real Docker evidence comes from the services
running in production, listed at the end.

## Deployment lifecycle

| Scenario | Result | Evidence |
|---|---|---|
| Successful deploy goes live only after the health check | PASS | `test_successful_deploy_goes_live` |
| Failed build keeps the previous release serving | PASS | `test_build_failure_keeps_previous_version_live` |
| Failed health check: deploy fails, new container removed, no traffic switch | PASS | `test_health_check_failure_fails_deploy` |
| Container crash during startup is reported with the app's error line | PASS | `test_crashing_container_fails_deploy`, `test_crash_reason_names_the_app_error` |
| Cancel before the build starts | PASS | `test_cancel_requested_before_build` |
| Rollback reuses the old image without a build | PASS | `test_rollback_skips_build` |
| Rollback to an image that was already removed fails with a clear reason | PASS | `test_rollback_to_a_removed_image_fails_with_a_clear_reason` |
| Worker restart mid-deploy: stale deployment failed and the service released | PASS | `test_stale_deployment_is_failed_and_service_released`, `test_orphaned_job_records_are_closed` |
| **Simultaneous deploys: an older deploy finishing last does not replace the newer one** | PASS (fixed today) | `test_older_build_finishing_last_never_replaces_a_newer_live_deploy`; it failed before the fix |
| Second deploy supersedes the first and retires its container | PASS | `test_second_deploy_supersedes_and_retires_old_container` |
| Redeploy of an unchanged commit reuses the image | PASS | `test_redeploy_of_an_unchanged_commit_reuses_the_image_without_building` |
| Changing a runtime-only variable reuses the image; changing a build variable rebuilds | PASS | `test_a_new_runtime_variable_redeploys_the_built_image_but_a_bundled_one_rebuilds` |
| Missing Django `SECRET_KEY` is generated and the app goes live | PASS | `test_app_that_stops_for_a_missing_secret_key_gets_one_and_goes_live` |
| Duplicate webhook delivery does not start a second build | PASS | `_already_deploying`; `test_github_access.py` |
| Operator alert for a failed deploy, a deploy with warnings, or a failed start | PASS | 4 tests in `test_pipeline.py` |

## Zero-downtime switch

| Step | Result | Notes |
|---|---|---|
| New immutable image and new container started separately | PASS | The container name includes the deployment ID |
| Health check (and Django host check) before the switch | PASS | Tests above |
| Atomic route-file switch | PASS | `write_route` |
| Connection draining | PARTIAL | Waits `ROUTE_SWITCH_GRACE_SECONDS`, then sends SIGTERM to the old container. In-flight request survival has **not been measured** under load, so zero-downtime is not claimed as verified |

## State model compared with the requested states

Rover's states are `queued, preparing, building, deploying, live, failed, cancelled, superseded`.

The finer steps exist as logged deploy steps, not as separate statuses:
- cloning
- pushing the image to the registry
- provisioning
- starting the container
- health checking

There is no `stopped` deployment state: stopping is a service state. There is no `rolling_back` state: a
rollback is a new deployment linked by `rollback_of_id`. Result: **PARTIAL**, by design.

## Real deployments on the production host (2026-12-09, read-only query)

| Service | Runtime | Status |
|---|---|---|
| isekai-tracker | Python (Django, gunicorn, migrate on start) | live; https 200 |
| portfolio | Node | live; https 200 |
| rover-nextjs-demo | Node (Next.js) | live; https 200 |
| blindspotiq | Node | live; https 200 |
| kiiitech-8 | Node | live; https 200 |

Deployment outcomes so far: 49 failed, 14 live, 7 superseded, 5 cancelled.

The failures were grouped by reason:
- **Caused by the user or the repository:** build errors (11), a wrong root directory, a runtime that could not
  be detected, a Next.js server app configured as a static site, missing `SECRET_KEY`, app crashes.
- **Caused by the platform, before earlier fixes:**
  - Turso stream errors during a build (7, on 2026-12-03)
  - the worker restarting mid-deploy (11)
  - the job queue being unavailable (3)
  - a lost database connection (1)

No new platform-caused failures were found after those fixes.

## Commands

```
cd backend && python -m pytest -q        # full suite
cd deployment-engine && python -m pytest -q
cd frontend && npx vitest run && npm run build
```
