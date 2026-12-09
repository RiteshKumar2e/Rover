# Rover security audit (2026-12-09)

**Scope.** Code review plus live probes that cannot cause damage, run on the single production host. There is no
staging environment, so active attack tooling (scanners, fuzzers, cross-tenant exploitation) was **not** run.
Those rows are marked BLOCKED.

**Labels.** PASS, FAIL, PARTIAL, BLOCKED, NOT TESTED.

## Authentication

| Check | Result | Evidence |
|---|---|---|
| Argon2 password hashes | PASS | `test_auth.py` (suite green) and the code in `routes/auth.py` |
| Opaque session tokens stored as SHA-256; HttpOnly, SameSite=Lax; Secure under HTTPS | PASS | `security/sessions.py`; `COOKIE_SECURE=true` in `compose.edge.yml` |
| CSRF: mutations need the `X-Rover-Client` header; the WebSocket checks Origin | PASS | `main.py`, `routes/services.py:421`; tests in `test_audit_regressions.py` |
| Password reset revokes all sessions; email tokens are single use and hashed | PASS | `test_auth.py` |
| Rate limits on authentication | PASS | `security/ratelimit.py`; tests |
| Expired sessions and tokens deleted | PASS (fixed today) | `test_housekeeping_removes_dead_sessions_and_tokens_only` |

## Authorization

| Check | Result | Evidence |
|---|---|---|
| Every non-public route needs an authenticated user | PASS | Route-by-route review. Public routes: auth flows, contact, `/plans`, `/regions`, and the signed webhook |
| Admin routes need `admin_user` | PASS | `admin_users.py`; `test_dashboard_access.py` |
| Object-level isolation: another org's ID returns 404 | PASS | `test_audit_regressions.py::test_outsider_cannot_read_or_change_any_resource_of_another_org`, `test_permissions.py` |
| Live cross-tenant attempts | BLOCKED | Needs staging |

## Containers

| Check | Result | Evidence |
|---|---|---|
| Non-root user, `--cap-drop=ALL`, `no-new-privileges`, read-only root filesystem, memory, CPU and PID limits | PASS | `test_pipeline.py::test_successful_deploy_goes_live` asserts the flags; `security/profile.py` |
| No Docker socket or privileged mode for customer workloads | PASS | Denylist in `security/profile.py` |
| Disk quotas on the writable layer and build workspace | FAIL (not implemented) | Listed as required in `docs/security.md` |
| Sandboxed runtime (gVisor or microVM) | FAIL (not installed) | `docker info` shows only `runc`. Container isolation is **not** equivalent to VM isolation |

## Network (probed live from a customer container)

| Target | Result |
|---|---|
| 169.254.169.254 (metadata) | PASS: blocked |
| 192.168.65.254, `host.docker.internal` (host) | PASS: blocked |
| 10.0.0.1, 192.168.1.1 (private networks) | PASS: blocked |
| `rover-redis-1`, `rover-api-1` (control plane) | PASS: no DNS, separate network |
| Another customer's container | PASS: no DNS, separate network |
| Traefik metrics port 8082 | PASS: connection refused |
| IPv6 bypass | PASS: IPv6 disabled on customer networks |
| Public internet | Allowed by design |
| DNS rebinding and alternate address encodings against the Git URL validator | PASS (unit level) | `security/urls.py` resolves the host and requires public IPs; tests in the engine suite |
| Forwarded-header spoofing by customer containers | PASS | `trustedIPs` covers the edge network only |

## Secrets

| Check | Result | Evidence |
|---|---|---|
| Fernet encryption at rest | PASS | `security/crypto.py` |
| Secret values never returned by the API | PASS | Only `services.py:320` decrypts, and only for `is_secret=False` |
| Build-time variables passed via a BuildKit secret mount, never as build args | PASS | `test_successful_deploy_goes_live` asserts `id=rover_env,src=` |
| Logs mask secret values, including generated `SECRET_KEY` values | PASS | `test_runtime_logs_mask_secret_env_values`, `test_missing_signing_key_is_generated_saved_and_masked` |
| Operator alert emails contain no log lines or secret values | PASS | Template tests |
| Rotation of `ROVER_ENCRYPTION_KEY` (re-encrypting stored values) | NOT TESTED | No rotation tool exists |

## Webhooks and GitHub

| Check | Result |
|---|---|
| HMAC-SHA256 signature checked in constant time | PASS (code and `test_github_access.py`) |
| A replayed or redelivered push does not start a second build | PASS (`_already_deploying`) |
| Installation tokens minted per build, scoped to one repository, never stored | PASS (code review) |
| Installation ownership check | PASS (`test_cannot_link_someone_elses_installation`) |

## Dependency vulnerabilities

| Check | Result | Evidence |
|---|---|---|
| Frontend production dependencies | PASS | `npm audit --omit=dev`: 0 vulnerabilities (info, low, moderate, high and critical all 0) |
| Backend dependencies | PASS | `uvx pip-audit -r backend/requirements.txt`: "No known vulnerabilities found" |

## Not run (no staging)

The following were not run: SQL injection, XSS, SSRF and path-traversal scanners, and Dockerfile-abuse fuzzing.
All are **NOT TESTED**. Parameterised
SQLAlchemy queries and the URL validator lower the risk, but have not been tested against attacks.
