# Rover test coverage (2026-12-09)

| Suite | Command | Result |
|---|---|---|
| Backend (API, auth, permissions, pipeline, quotas, domains, GitHub, regions, lifecycle) | `cd backend && python -m pytest -q` | **PASS**: 239 passed (after today's fixes; 237 before them) |
| Deployment engine (detection, Dockerfile generation, runtime adapter, build speed) | `cd deployment-engine && python -m pytest -q` | **PASS**: 98 passed |
| Frontend unit and route tests (Vitest) | `cd frontend && npx vitest run` | **PARTIAL**: 60/60 on a re-run. The first run had 2 failures (`otp.test.tsx`, `projectLifecycle.test.tsx`) under CPU load; those pass alone and on full re-runs, so they are flaky |
| Frontend production build | `cd frontend && npm run build` | **PASS** |
| Dependency audit | `npm audit --omit=dev`, `uvx pip-audit -r backend/requirements.txt` | **PASS**: 0 known vulnerabilities |

Tests always use a throwaway libSQL file in a temp folder (`backend/tests/conftest.py`), never the Turso
production database.

## Coverage by area

| Area | Covered by | Status |
|---|---|---|
| Unit | Engine suite, `test_state_machine.py` | PASS |
| API | `test_services_api.py`, `test_audit_regressions.py` | PASS |
| Authentication | `test_auth.py`, `test_oauth.py` | PASS |
| Authorization and tenant isolation | `test_permissions.py`, `test_audit_regressions.py`, `test_dashboard_access.py` | PASS |
| GitHub webhooks and installations | `test_github_access.py` | PASS |
| Build engine and runtime lifecycle | `test_pipeline.py`, `test_runtime_adapter.py` | PASS |
| Rollback | `test_pipeline.py` | PASS |
| Domains | `test_domains.py`, `test_edge.py` | PASS at unit level. Real certificate issuance: NOT TESTED (TLS ends at Cloudflare) |
| Usage accounting and quotas | `test_quotas.py`, bandwidth tests in `test_pipeline.py` | PASS |
| Security regressions | `test_audit_regressions.py` | PASS |
| Framework builds on real Docker | `deployment-engine/scripts/smoke_runtimes.py` | NOT TESTED today |
| End-to-end deploy | `infrastructure/scripts/e2e_deploy.py` | NOT TESTED today |
| Browser end-to-end and accessibility | `frontend/scripts/audit.mjs` | NOT TESTED today |
| Load | `benchmarks/autocannon` | BLOCKED: no staging |

## Tests added in this audit

- `test_older_build_finishing_last_never_replaces_a_newer_live_deploy`
- `test_housekeeping_removes_dead_sessions_and_tokens_only`
- Earlier the same day: 4 operator alert tests, plus tests for secret-key generation and image reuse
