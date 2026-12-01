# Rover

**Build. Deploy. Run.** A developer cloud platform: connect a Git repository, and Rover builds it
in an isolated worker, runs it in a hardened container and serves it on a URL, with live logs,
metrics, custom domains and plan-based quotas.

- `frontend/`: React 19 + Vite + TypeScript, Astryx design system
- `backend/`: FastAPI control plane, SQLAlchemy + Alembic, ARQ worker (build plane + runtime agent)
- `deployment-engine/`: runtime detection, Dockerfile generation, container hardening, routing
- `infrastructure/`: Dockerfiles, Traefik, monitoring
- `docs/`: [architecture](docs/architecture.md), [security](docs/security.md), [database & Turso](docs/database.md), [regions](docs/regions.md), [build configuration](docs/build-configuration.md), [launch checklist](docs/launch-checklist.md)

## Run everything with Docker
Requires Docker Engine (Linux host recommended; the worker controls the host Docker daemon).

```bash
cp backend/.env.example backend/.env      # set ROVER_SECRET_KEY and ROVER_ENCRYPTION_KEY
cp frontend/.env.example frontend/.env    # public VITE_* values only
docker compose --env-file backend/.env up --build
```
- Dashboard: http://localhost:5173 (sign up; the verification link is printed in the `api` logs
  while `EMAIL_BACKEND=console`)
- Deployed services: http://{service-slug}.localhost (through Traefik on port 80)
- API docs: http://localhost:5173/api/docs
- Monitoring: `docker compose --profile monitoring up -d` (Grafana on :3000)

## Develop locally without Docker (UI + API)
```bash
# backend (Python 3.12 via uv)
cd backend
uv venv --python 3.12 .venv && uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000

# frontend
cd frontend && npm install && npm run dev     # http://localhost:5173, proxies /api to :8000
```
Builds and deploys need Redis and the worker with a Docker daemon (`arq app.workers.worker.WorkerSettings`).
Without them the dashboard works and deployments fail honestly with "build plane unavailable".

The Astryx CLI needs Node ≥ 22.13: `scripts/astryx.sh <command>` runs it under a portable Node 22.

## Tests
```bash
cd backend && .venv/Scripts/python -m pytest ../deployment-engine/tests tests   # 119 tests
cd backend && ROVER_TEST_DB=libsql .venv/Scripts/python -m pytest tests     # same API suite on the Turso (libSQL) driver
cd frontend && npm test && npm run typecheck && npm run lint && npm run build  # 34 tests
cd frontend && node scripts/auth-check.mjs <url>; node scripts/endpoint-check.mjs <url>  # real-browser auth checks
cd frontend && node scripts/audit.mjs   # mobile/desktop + a11y audit (needs preview + API running)
docker compose config --quiet           # compose validation
```

## Key configuration
See [backend/.env.example](backend/.env.example) and [frontend/.env.example](frontend/.env.example). Highlights: `DEPLOYMENT_BASE_DOMAIN` (generated hostnames are
`{slug}.{DEPLOYMENT_BASE_DOMAIN}`; never hardcoded), `ROVER_OCI_RUNTIME` (e.g. `runsc`),
`GITHUB_APP_*` (optional; public Git URLs work without it), `ENFORCE_HTTPS` / `COOKIE_SECURE`.

Plan limits are data, not code: the proposed free tier (2,000 shared instance hours, 10 GB
bandwidth, 25 services, 3 custom domains, 512 MB / 0.5 vCPU per instance, 500 build minutes) is
seeded once and editable via `PUT /api/admin/plans/{slug}/entitlements`.
