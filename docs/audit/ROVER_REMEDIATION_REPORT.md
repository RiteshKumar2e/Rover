# Rover remediation report (2026-12-09)

Problem numbers (B1, B2, ...) refer to [AUDIT_BASELINE.md](AUDIT_BASELINE.md). Each fix shows the root cause,
the change and the evidence.

## Fixed

### B1. An older deploy could replace a newer live one (HIGH, P1): PASS

- **Root cause.** `create_deployment` supersedes only *queued* deploys of a service. A deploy that is already
  building keeps running, and the worker runs up to 4 jobs at once, so two deploys of one service could run side
  by side. The route switch promoted whichever finished last, without comparing their age.
- **Fix.**
  - `pipeline.build_and_deploy`: just before writing the route, if the service's current deployment was
    created after this one, raise `NewerDeploymentLive`.
  - The older deploy's container is removed and the deploy moves to `superseded` with a reason.
  - Traffic, the route file and `current_deployment_id` are not touched.
  - `state_machine`: added `deploying → superseded`.
- **Test.** `test_older_build_finishing_last_never_replaces_a_newer_live_deploy` in `backend/tests/test_pipeline.py`.
- **Evidence.**
  - Guard temporarily removed: `AssertionError: assert 'live' == 'superseded'`, so the old commit went live.
  - Guard in place: PASS.
- **Remaining.** A check-then-write window of a few milliseconds is left between two separate transactions.
  Closing it needs a per-service lock (row lock or Redis lock).

### B2. Redirect loop for HTTPS-enforcing apps (HIGH): PASS

- **Root cause.** Traefik does not trust forwarded headers by default. It rewrote Cloudflare's
  `X-Forwarded-Proto: https` to `http`.
- **Fix.** `infrastructure/traefik/traefik.yml`: `entryPoints.web.forwardedHeaders.trustedIPs:
  ["172.22.0.0/16"]`. This is the edge network the tunnel uses. Customer containers sit on their own networks
  and cannot set the header.
- **Evidence.** `https://isekai-tracker.riteshkr.xyz/login`:
  - before: `301 → itself`, looping forever
  - after: `200`

### B4. Expired sessions and tokens never deleted (MEDIUM): PASS

- **Fix.** `pipeline.prune_expired_credentials()` runs in every hourly `housekeeping` run, independent of log
  retention. It deletes:
  - sessions that expired or were revoked more than 7 days ago
  - email tokens that expired or were used more than 7 days ago
- **Test.** `test_housekeeping_removes_dead_sessions_and_tokens_only`. It checks that live sessions, sessions
  inside the grace period and unexpired tokens are kept. The existing retention test was updated for the new keys.

### B6. Operator alert links pointed to localhost (MEDIUM): PASS

- **Fix.** `compose.edge.yml`: the worker gets `APP_URL: https://rover.riteshkr.xyz`.
- **Evidence.** `docker exec rover-worker printenv APP_URL` returns `https://rover.riteshkr.xyz`.

### Also delivered earlier on 2026-12-09

- **Operator alert emails.** Failed deploys, deploys with warnings and failed start, restart or stop actions are
  emailed to `ALERT_INBOX`. Code: `app/services/ops_alerts.py`, template `operator_alert`. Covered by 4 tests.
- **Django without `SECRET_KEY`.** Rover generates the key, stores it encrypted and the deploy finishes with a
  warning.
- **Faster redeploys.** A change to a runtime-only variable reuses the built image instead of rebuilding.

## Open (not fixed)

| # | Why it is open | What it needs |
|---|---|---|
| B3 | Pinning the edge network's subnet means recreating `rover_rover-edge`, which drops the tunnel briefly | Owner approval for a short maintenance window |
| B5 | A guard needs a reliable "this is the public stack" signal. Until then it is documented in the README (Troubleshooting) | A start script that always includes `compose.edge.yml`, or a required `DEPLOYMENT_BASE_DOMAIN` |
| B7 | Flaky only under CPU load | Raise the timeouts for those two tests or make their waits deterministic |
| B8 | Retention length is an operator choice | Set `LOG_RETENTION_DAYS` and `METRICS_RETENTION_DAYS` |

## Files modified in this audit

- `backend/app/workers/pipeline.py`: `NewerDeploymentLive`, promotion guard, `prune_expired_credentials`
- `backend/app/services/state_machine.py`: `deploying → superseded`
- `backend/tests/test_pipeline.py`: 2 new tests, 1 updated
- `docs/audit/*`: these reports
- `graphify-out/*`: refreshed graph

## Deployed

- The API and worker were rebuilt with `docker compose --env-file backend/.env -f docker-compose.yml -f
  compose.edge.yml up -d --build api worker`, after confirming that no deployment was in progress.
- Both containers are healthy.
- `rover`, `isekai-tracker` and `portfolio` answer 200, and no route file contains `localhost`.
