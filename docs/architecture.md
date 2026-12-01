# Rover architecture

Rover is split into three planes. The boundary that matters most: **the control plane never
executes customer code and never has access to a Docker daemon.**

```
 Browser ──► frontend (nginx, SPA) ──/api──► API (FastAPI)  ──► Turso (libSQL)
                                               │   ▲
                                     enqueue   │   │ status, logs, metrics (DB)
                                               ▼   │
                                            Redis (ARQ queue)
                                               │
                                               ▼
                         worker (build plane + runtime agent) ──► Docker daemon (worker host)
                              │  git clone → BuildKit build → hardened container
                              │  writes Traefik route file after health check
                              ▼
 Internet ──► Traefik (file provider, Let's Encrypt) ──► rover-net-<slug> ──► customer container
```

## Control plane (`backend/`)
- **API** (`app/main.py`, `app/api/routes/*`): auth, orgs, projects, services, deployments, env vars,
  domains, usage/plans, GitHub App, webhooks, logs (REST + WebSocket), metrics.
- **State machine** (`app/services/state_machine.py`): every status change is validated and
  written as a `DeploymentEvent`. Statuses: queued → preparing → building → deploying → live, or
  failed / cancelled / superseded.
- **Plans & quotas** (`app/services/quotas.py`): limits live in `plans` / `plan_entitlements`
  rows; admins edit them with `PUT /api/admin/plans/{slug}/entitlements`. Usage is metered into
  `usage_records` keyed by billing period (monthly reset by rolling the period).
- **Queue handoff** (`app/workers/queue.py`): the API only enqueues jobs. If Redis is down the
  deployment is marked failed with that reason. Nothing pretends to deploy.

## Build plane + runtime agent (`backend/app/workers/`, `deployment-engine/`)
- `pipeline.build_and_deploy`: shallow clone (validated URL, optional GitHub installation token
  passed per-command), runtime detection, generated Dockerfile (or the repo's), BuildKit build with
  env vars mounted as a BuildKit secret, hardened `docker run`, HTTP health check, atomic Traefik
  route switch, retire the previous container. If a deploy fails, the previous version keeps serving.
- `runtime_sweep` (every 30 s): container state, `docker stats`, health check, new log lines,
  metered instance-seconds from real elapsed running time.
- `deployment-engine/rover_engine`: stdlib-only, unit-tested building blocks:
  `runtimes/detect.py` (pluggable detectors), `builders/dockerfile_gen.py`, `builders/source.py`,
  `orchestration/docker_runtime.py`, `routing/traefik.py`, `security/profile.py`, `security/urls.py`.

## Runtime plane
- One Docker bridge network per service (`rover-net-<slug>`), joined only by Traefik and the
  worker, never by control-plane networks.
- Routes: `{slug}.{DEPLOYMENT_BASE_DOMAIN}` plus verified custom domains, written as Traefik
  file-provider config; HTTPS via Let's Encrypt with HTTP→HTTPS redirect when enabled.

## Frontend (`frontend/`)
React 19 + Vite + TypeScript, Astryx design system (`@astryxdesign/core`, neutral theme, light
default + dark mode), React Router (lazy routes), TanStack Query, React Hook Form + Zod, Lucide icons.
