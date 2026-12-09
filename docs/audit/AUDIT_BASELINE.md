# Rover audit baseline (2026-12-09)

Starting point for the 2026-12-09 audit. It describes the code at commit `1c3f4ed`, before the fixes in
[ROVER_REMEDIATION_REPORT.md](ROVER_REMEDIATION_REPORT.md).

## How the code was explored

- **Knowledge graph.** `graphify update .` rebuilt `graphify-out/graph.json`, `graph.html` and `GRAPH_REPORT.md`
  (3207 nodes, 8624 edges, 211 communities). `graphify query` located the code behind deployment promotion,
  supersession and route switching, and pointed to `pipeline.py`, `state_machine.py` and `models/deployments.py`.
- **Reading the code.** The highest-risk paths were read directly:
  - the GitHub webhook and installation flow (`api/routes/github.py`)
  - deployment creation and cancellation (`services/deploys.py`)
  - the build-and-deploy pipeline and route switch (`workers/pipeline.py`)
  - the state machine
  - every API route's authentication dependency
  - secret decryption sites
  - housekeeping jobs
  - the Traefik and Cloudflare edge
- **Probes on the live host.** Read-only queries ran against the live database. Network connection attempts
  ran from inside a running customer container. Nothing destructive was run.

## Architecture

```
Browser ─► frontend (nginx SPA, :8080) ─/api─► API (FastAPI) ─► Turso (libSQL)
                                                 │ enqueue (ARQ / Redis)
                                                 ▼
                         worker (ARQ, max_jobs=4) ─► Docker daemon ─► BuildKit builder (rover-builder)
                                                 │  writes Traefik route files after the health check
Internet ─► Cloudflare named tunnel (TLS ends) ─► Traefik :80 ─► rover-net-<slug> ─► customer container
```

| Component | Location | Notes |
|---|---|---|
| API | `backend/app/main.py`, `app/api/routes/*` (10 routers) | No Docker access |
| State machine | `app/services/state_machine.py` | Statuses: queued, preparing, building, deploying, live, failed, cancelled, superseded |
| Worker | `app/workers/worker.py`, `pipeline.py` | Clone → detect → Dockerfile → BuildKit → hardened `docker run` → health check → route switch |
| Engine | `deployment-engine/rover_engine` | Detection, Dockerfile generation, Docker runtime, Traefik config, security profile |
| Edge | `infrastructure/traefik/traefik.yml`, `compose.edge.yml` | File provider; TLS ends at Cloudflare |
| Egress | `scripts/harden-worker-host.sh`, `egress-guard` service | iptables `DOCKER-USER` rules for `rvr+` bridges |
| Frontend | `frontend/src` | React 19, Vite, Astryx, TanStack Query |
| Scheduled jobs | `worker.py` cron | `runtime_sweep` every 30 s, `reconcile` every 10 min, `heartbeat`, hourly `housekeeping` |

## Problems identified

| # | Severity | Problem | Files | Proposed fix | How to verify |
|---|---|---|---|---|---|
| B1 | HIGH | Two deploys of one service can run at once, since only *queued* deploys are superseded. Whichever finishes **last** takes traffic, so an older commit can replace a newer live one | `workers/pipeline.py`, `services/state_machine.py` | Before switching traffic, refuse to promote a deploy older than the live one | Regression test: the older deploy finishes after the newer one |
| B2 | HIGH | Traefik replaced Cloudflare's `X-Forwarded-Proto: https` with `http`. Apps that redirect to HTTPS (Django `SECURE_SSL_REDIRECT`) looped forever (`ERR_TOO_MANY_REDIRECTS`) | `infrastructure/traefik/traefik.yml` | `forwardedHeaders.trustedIPs` for the edge network only | Live: Isekai went from a redirect loop to 200 |
| B3 | MEDIUM | `trustedIPs` names the edge network's subnet, but the network's subnet is not pinned in compose. If the network is recreated with another subnet, B2 returns | `traefik.yml`, `docker-compose.yml` | Pin the subnet (requires recreating `rover_rover-edge`, a short outage) | After recreation, redirects still resolve |
| B4 | MEDIUM | Expired or revoked `user_sessions` and used or expired `email_tokens` were never deleted, so these tables grow without limit | `workers/pipeline.py` (housekeeping) | Delete them after a 7-day grace period in the hourly housekeeping job | Regression test |
| B5 | MEDIUM | Starting the stack without `compose.edge.yml` rewrites every route to `<slug>.localhost`: all customer sites answer 404 (seen on 2026-12-09) | `docker-compose.yml`, operations | Documented in the README; a code guard is still open | Manual |
| B6 | MEDIUM | The worker had no `APP_URL` in the edge overlay, so operator alert links pointed to `localhost` | `compose.edge.yml` | Set `APP_URL` for the worker | Live: the worker's environment shows the public URL |
| B7 | LOW | Two frontend tests (`otp`, `projectLifecycle`) fail under CPU load and pass when run again | `frontend/src/test` | Not fixed yet | Repeated runs |
| B8 | LOW | Log and metric retention is off by default (`LOG_RETENTION_DAYS=0`) | `core/config.py` | Operator decision | n/a |
| B9 | INFO | Customer containers use `runc`. gVisor (`runsc`) is supported by configuration but not installed | host | Install gVisor on a Linux worker host | `docker info` runtimes |
| B10 | INFO | There is no staging environment, so load tests and cross-tenant penetration tests cannot run safely | infrastructure | Provision staging | n/a |

## Checked and found sound (no change needed)

- **Webhooks.**
  - The HMAC-SHA256 signature is verified in constant time.
  - Ping events are handled.
  - Only `refs/heads/*` pushes are accepted, and deleted branches are ignored.
  - Services match on installation, repository and branch.
  - A redelivered or replayed push of a commit that is already building or live is ignored.
- **Linking an installation.** Signed state is used, and GitHub user-to-server confirmation or a creation-time
  check proves ownership.
- **Authentication on every route.** Every API route needs `current_user` or `admin_user`, except public auth,
  contact, the plan list, the region list and the signed webhook. The log WebSocket checks Origin, the session
  and org membership again.
- **Secrets.** Values are decrypted only for the worker's environment, for OAuth state cookies and for
  non-secret variables in the API response. Secret values are never returned.
- **Network isolation, probed live from the `isekai-tracker` container.**
  - Blocked: cloud metadata, the Docker Desktop host, `host.docker.internal`, 10/8 and 192.168/16.
  - Not resolvable: the control-plane containers (Redis, API) and other customers.
  - Not reachable: Traefik's metrics port.
  - Allowed: the public internet.
  - IPv6 is disabled on customer networks.
