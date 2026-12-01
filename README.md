# Rover

**Build. Deploy. Run.** Rover is a self-hosted developer platform in the style of Render: connect a Git
repository, and Rover inspects it, builds it in an isolated build step, runs it in a hardened container,
routes traffic to it and shows live logs, events, metrics and deploy history.

> **Current stage: private beta on a single Windows laptop.** Rover runs on Docker Desktop, stores data in
> Turso and is reached through temporary Cloudflare Quick Tunnel URLs. It costs ₹0 and needs no domain
> or credit card. It is **not** production cloud hosting: there is no redundancy, URLs change when tunnels
> restart, and customer code runs on your machine. Only invite people and repositories you trust.

---

## Contents
1. [Architecture](#1-architecture)
2. [Prerequisites](#2-prerequisites)
3. [Docker Desktop and WSL2](#3-docker-desktop-and-wsl2)
4. [Turso database](#4-turso-database)
5. [Configure Rover](#5-configure-rover)
6. [GitHub App and sign-in](#6-github-app-and-sign-in)
7. [Start Rover](#7-start-rover)
8. [Public access with Cloudflare Quick Tunnel](#8-public-access-with-cloudflare-quick-tunnel)
9. [Deploy a repository](#9-deploy-a-repository)
10. [Logs, restart and stop](#10-logs-restart-and-stop)
11. [Private beta controls](#11-private-beta-controls)
12. [Troubleshooting](#12-troubleshooting)
13. [Security limitations](#13-security-limitations)
14. [Backup and recovery](#14-backup-and-recovery)
15. [Development](#15-development)
16. [Repository layout](#16-repository-layout)

---

## 1. Architecture

```
 Browser ──https──► Cloudflare Quick Tunnel ──► frontend (nginx: SPA + /api proxy) ──► api (FastAPI)
                    *.trycloudflare.com          127.0.0.1:8080                         │
                                                                                         ├─► Turso (libSQL)  all data
                                                                                         └─► Redis           build queue
                                                                                                │
 Visitors ──https──► per-service Quick Tunnel ──► traefik (gateway) ──► service container   worker ◄┘
                     (one per live service)        Host-based routes      (hardened)          │  Docker Engine
                                                                                               └─ BuildKit builds
```

| Component | What it does | Runs as |
|---|---|---|
| **frontend** | React + TypeScript + Vite app, served by nginx; proxies `/api` to the API (same origin, so cookies work) | container, `127.0.0.1:8080` |
| **api** | FastAPI control plane: auth, GitHub, projects, services, deploy records. Never runs customer code and has no Docker access | container |
| **worker** | Deployment worker: clones, detects, builds with BuildKit, starts containers, health-checks, routes, collects logs and metrics. The only component with Docker access | container |
| **redis** | Build queue and worker heartbeats. Password-protected; bound to `127.0.0.1` | container |
| **traefik** | Gateway for deployed services; routes by host name, only after a health check passes | container |
| **cloudflared** | Temporary public URL for the Rover app (optional `tunnel` profile) | container |
| **Turso** | Every record: users, workspaces, projects, services, deployments, events, env-var metadata | hosted, free tier |

The deploy pipeline is: repository validation → source checkout → build detection → isolated image build
→ image start → health check → gateway route → public URL → logs and status. A failed step stops the
deploy with the reason; the previous live version keeps serving.

More detail: [docs/architecture.md](docs/architecture.md), [docs/security.md](docs/security.md),
[docs/database.md](docs/database.md), [docs/build-configuration.md](docs/build-configuration.md),
[docs/regions.md](docs/regions.md).

## 2. Prerequisites

| Need | Notes |
|---|---|
| Windows 11 with WSL2 | Virtualisation enabled in BIOS |
| Docker Desktop | WSL2 backend; about 6 GB of the 12 GB RAM is enough for Rover plus a few small services |
| A Turso account | Free tier; sign up with GitHub at https://turso.tech, no card needed |
| Git, PowerShell 5.1+ | Built into Windows 11 / Git for Windows |
| Optional: a GitHub account | For private repositories, auto-deploy on push and "Sign in with GitHub" |

No domain, credit card or paid cloud resources are needed.

## 3. Docker Desktop and WSL2

1. Install Docker Desktop and choose **Use WSL 2 based engine** (Settings → General).
2. Keep the data on a drive with space: Settings → Resources → Advanced → *Disk image location*
   (for example `D:\DockerDesktopWSL`).
3. Optional, limit WSL2 memory so Windows stays responsive. Create `%UserProfile%\.wslconfig`:
   ```ini
   [wsl2]
   memory=6GB
   processors=4
   ```
   Then run `wsl --shutdown` in PowerShell and start Docker Desktop again.
4. Check it works:
   ```powershell
   docker version
   docker run --rm hello-world
   ```

## 4. Turso database

Rover stores everything in Turso and **refuses to start without it**; there is no local database fallback.

1. Install the Turso CLI inside WSL (`wsl` in PowerShell), or use the web dashboard:
   ```bash
   curl -sSfL https://get.tur.so/install.sh | bash
   turso auth login
   turso db create rover
   turso db show rover --url          # libsql://rover-<you>.turso.io
   turso db tokens create rover       # long token
   ```
2. Put the URL and token in `backend\.env` (next section).
3. Create the tables (once, and after every update):
   ```powershell
   cd backend
   .venv\Scripts\python -m alembic upgrade head
   ```
   The API container also runs `alembic upgrade head` when it starts.

## 5. Configure Rover

Settings live in two files, never committed:

| File | Contains | Visible to browsers? |
|---|---|---|
| `backend\.env` | Turso URL and token, secrets, GitHub App, Redis password, beta controls | No |
| `frontend\.env` | Public `VITE_*` values only (site URL, contact e-mail, Turnstile site key) | Yes, baked into the app |

Start from the examples and fill them in:
```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
notepad backend\.env
```

Generate secrets in PowerShell:
```powershell
# ROVER_SECRET_KEY and REDIS_PASSWORD
python -c "import secrets; print(secrets.token_urlsafe(32))"
# ROVER_ENCRYPTION_KEY (encrypts environment variables and tokens at rest)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Required in `backend\.env`:
```ini
DATABASE_URL=libsql://rover-<you>.turso.io      # TURSO_DATABASE_URL is accepted too
TURSO_AUTH_TOKEN=<token>
ROVER_SECRET_KEY=<random>
ROVER_ENCRYPTION_KEY=<fernet key>
REDIS_PASSWORD=<random>
REDIS_URL=redis://:<same password>@localhost:6379/0
```

Recommended for the beta (see [section 11](#11-private-beta-controls)):
```ini
TRUSTED_REPOS=<your-github-username>
SIGNUP_ALLOWLIST=you@example.com,friend@example.com
SERVICE_TUNNELS=true
MAX_CONCURRENT_BUILDS=1
```

## 6. GitHub App and sign-in

Rover uses two **different** GitHub registrations. Don't mix up their IDs:

| | GitHub **OAuth app** | GitHub **App** |
|---|---|---|
| Purpose | "Sign in with GitHub" | Repository access, auto-deploy on push, commit statuses |
| Settings | `GITHUB_CLIENT_ID` (starts `Ov23…`), `GITHUB_CLIENT_SECRET` | `GITHUB_APP_ID` (number), `GITHUB_APP_SLUG`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET` |
| Callback | `<APP_URL>/api/auth/oauth/github/callback` | Setup URL `<APP_URL>/api/github/setup`, webhook `<APP_URL>/api/github/webhook` |

GitHub App permissions: **Contents: read**, **Metadata: read**, **Commit statuses: read & write**.
Events: **Push**, **Installation**. After installing it, open **Integrations** in Rover to confirm that the
account shows as *Connected*. If something is missing, that page lists the exact setting.

Public repositories also work **without** the GitHub App: choose *Public Git URL* when creating a service.

Because Quick Tunnel URLs change, the GitHub callback, setup and webhook URLs must be updated whenever the
tunnel URL changes. `scripts\start-tunnel.ps1` prints the exact values to paste.

## 7. Start Rover

```powershell
cd D:\Desktop\Rover
powershell -ExecutionPolicy Bypass -File scripts\start-rover.ps1
```

The script:
- starts Docker Desktop if needed
- checks `backend\.env`
- builds and starts redis, api, worker, traefik and frontend
- waits until each one is healthy

Open **http://localhost:8080**.

| Command | Purpose |
|---|---|
| `scripts\start-rover.ps1 -NoBuild` | Start without rebuilding images (faster) |
| `scripts\check-rover.ps1` | Check Docker, containers, API, Turso, Redis, worker heartbeat, tunnels and deployed apps |
| `scripts\stop-rover.ps1` | Stop the platform (data is kept) |
| `scripts\stop-rover.ps1 -IncludeApps` | Also stop deployed services and their tunnels |

Inside Rover, **Infrastructure** shows the same live status: Turso latency and schema version, queue,
worker, Docker engine, memory available to Docker, running containers, active builds and tunnel URL.

## 8. Public access with Cloudflare Quick Tunnel

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-tunnel.ps1 -UpdateEnv
```

- Starts `cloudflared` and prints a URL like `https://random-words.trycloudflare.com`. It also checks that
  the URL reaches the Rover API.
- `-UpdateEnv` writes the URL to `APP_URL`, so e-mail links and sign-in redirects use it, and restarts the
  API and worker.
- Prints the GitHub and Google callback URLs to update.

**Know the limits:**
- The URL is **temporary**. It changes whenever the tunnel restarts (reboot, Docker restart,
  `start-tunnel.ps1 -Restart`). Share it again after a change.
- Quick Tunnels have no uptime guarantee and are meant for testing.
- When the laptop sleeps or shuts down, Rover and every deployed service are offline.

For a permanent hostname, Rover ships a named-tunnel overlay for **riteshkr.xyz**: `rover.`, `app.` and
`api.riteshkr.xyz` for the platform, and `<service>.riteshkr.xyz` for each deployed service. Setup (DNS cleanup,
tunnel token, public hostnames, OAuth callbacks), commands, tests and troubleshooting are in
[docs/CUSTOM_DOMAIN.md](docs/CUSTOM_DOMAIN.md). In short:

```powershell
# after adding CLOUDFLARE_TUNNEL_TOKEN to backend/.env
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml up -d --build
```

## 9. Deploy a repository

1. Sign in, then **Services → New service**.
2. Choose **Web service** (a server listening on `$PORT`) or **Static site** (build output served by Rover).
3. Pick the GitHub repository and branch, or paste a public Git URL.
4. Rover inspects the repository and suggests the root folder, runtime, package manager, and build and
   start commands, showing the evidence for each. Change anything you need; your changes are kept.
5. Add environment variables. Paste a `.env` with **Import .env** or **Bulk edit**. Secrets are encrypted
   and never shown again.
6. Review, then **Create and deploy**. The page follows the build live.

When it is live, the service page shows its public URL. With `SERVICE_TUNNELS=true` this is a temporary
`trycloudflare.com` address, labelled as such.

Supported runtimes:

| Runtime | How it is built |
|---|---|
| Node.js | npm, pnpm, yarn or bun |
| Python | pip, uv, poetry or pipenv; FastAPI, Flask and Django detected |
| Go, Rust, Java | Maven or Gradle |
| Docker | Your `Dockerfile` |
| Static sites | Served by nginx |

Ruby, PHP and others are detected but need a Dockerfile. Your app must listen on `0.0.0.0:$PORT`. A
frontend dev-server port such as Vite's 5173 is never used in deployment.

## 10. Logs, restart and stop

On a service page:

| Tab | Shows |
|---|---|
| **Logs** | Build, Deploy and Runtime streams, with search, level and time filters, pause/resume, copy and download |
| **Events** | Every deploy step plus setting, environment, domain, restart and stop changes, with who made them |
| **Deploys** | History with commit, trigger, status and duration; logs, redeploy, rollback and cancel |
| **Metrics** | CPU, memory, network, restarts and health, sampled every 30 s from the container |

**Actions → Restart / Stop**, and **Start** when stopped. **Deploy** builds the latest commit.

From PowerShell:
```powershell
docker compose --env-file backend\.env logs -f worker      # build/deploy activity
docker compose --env-file backend\.env logs -f api
docker ps --filter "name=rover-svc-"                        # deployed services
```

## 11. Private beta controls

Customer code runs on your laptop, so restrict who can use it:

| Setting | Effect |
|---|---|
| `TRUSTED_REPOS=owner,owner/repo` | Only these repositories can be built, checked when a service is created and on every deploy (including pushes). Others get a clear refusal |
| `SIGNUP_ALLOWLIST=a@x.com,@team.org` | Only these e-mails or domains can create accounts, by password, GitHub or Google |
| `MAX_CONCURRENT_BUILDS=1` | One image build at a time; others wait in the queue |
| `BUILD_TIMEOUT_SECONDS=1800` | Builds are stopped after this long |
| `SERVICE_TUNNELS=true` | Each live service gets its own temporary public URL |

`start-rover.ps1` and the Infrastructure page warn while `TRUSTED_REPOS` or `SIGNUP_ALLOWLIST` is empty.

## 12. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "No Rover worker is online in Local worker" | The worker or Redis is down, or the API has an old Redis password. Run `scripts\check-rover.ps1`; restart with `scripts\start-rover.ps1 -NoBuild` |
| Startup fails: "DATABASE_URL must be a Turso URL" | `backend\.env` is wrong, **or** your terminal has an old `DATABASE_URL` / `ROVER_DISABLE_DOTENV`. Run `Remove-Item Env:DATABASE_URL, Env:ROVER_DISABLE_DOTENV -ErrorAction SilentlyContinue` |
| "is not on this Rover installation's trusted repository list" | Add the owner to `TRUSTED_REPOS`, then `docker compose --env-file backend\.env up -d api worker` |
| Tunnel prints no URL | Cloudflare rate-limits Quick Tunnels; wait a minute and run `start-tunnel.ps1 -Restart` |
| Public URL stopped working | The tunnel restarted and has a new URL; run `start-tunnel.ps1` to print it. Service URLs update on the service page |
| Deploy fails at the health check | The app must listen on `0.0.0.0:$PORT` and answer the health-check path (default `/`) |
| Browser shows "Outdated Optimize Dep" in development | Vite rebuilt its dependency cache; hard-refresh (Ctrl+Shift+R) or restart `npm run dev -- --force` |
| Sign in with GitHub fails after a tunnel restart | Update the OAuth callback URL printed by `start-tunnel.ps1` |

## 13. Security limitations

What is in place:
- **Customer containers:**
  - run as a non-root user
  - read-only filesystem
  - all Linux capabilities dropped, `no-new-privileges`
  - memory, CPU, PID and file-handle limits
  - log rotation
  - their own Docker network per service
  - never get the Docker socket and are never privileged
- **Build environment variables** are passed as BuildKit secrets, never into image layers.
- **The control plane is separate:** the API has no Docker access, and customer networks cannot reach the
  API, Turso credentials or worker.
- **Redis** requires a password and only listens on `127.0.0.1`.
- **Secrets at rest:** environment-variable values are encrypted (Fernet); session tokens are stored hashed;
  passwords use Argon2.

What is **not** in place, and why this is an invite-only beta:
- **Containers share your laptop's kernel.** Docker isolation is not a security boundary for hostile code;
  gVisor or microVMs would be needed. That is why `TRUSTED_REPOS` exists.
- **Customer containers have normal internet access** and can reach services on your laptop through
  Docker Desktop's `host.docker.internal`. Don't run other unprotected services on the host.
- **No cloud metadata endpoint exists on a laptop,** but there is no egress firewall either.
- **Quick Tunnel URLs are public:** anyone with a URL can reach that service.
- **One machine:** no redundancy, backups of running services or uptime guarantee.

## 14. Backup and recovery

- **Database:** Turso keeps point-in-time history on its free tier. Export a copy:
  `turso db shell rover .dump > rover-backup.sql` (inside WSL). To copy into another Turso database:
  [docs/database.md](docs/database.md#copy-data-between-turso-databases).
- **Configuration:** back up `backend\.env` and `frontend\.env` somewhere private. They hold your secrets;
  never commit them.
- **Deployed services** are rebuilt from Git, so their images and containers can be recreated at any time
  with **Deploy**.
- **Lost Docker data** (reinstall or reset): run `scripts\start-rover.ps1`. Rover's data lives in Turso,
  so only the images need rebuilding.

## 15. Development

Run the UI and API outside Docker with hot reload, while Redis and the worker run in Docker:
```powershell
# API (Python 3.12, uv)
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

# UI
cd frontend
npm install
npm run dev                                   # http://localhost:5173, proxies /api to :8000

# Redis + worker
docker compose --env-file backend\.env up -d redis worker traefik
```

Tests (the backend suite uses a temporary database file it creates and deletes; it never touches Turso):
```powershell
cd backend;  .venv\Scripts\python -m pytest tests ..\deployment-engine\tests
cd frontend; npm test; npm run typecheck; npm run lint; npm run build
docker compose --env-file backend\.env config --quiet
python deployment-engine\scripts\smoke_runtimes.py           # real Docker builds of Go/Rust/Java samples
```

End-to-end deploy check on a separate container stack that uses the same Turso database. It deletes its
own test records afterwards:
```powershell
docker compose -p rover-e2e --env-file backend\.env -f docker-compose.yml -f infrastructure\compose\e2e.override.yml up -d
backend\.venv\Scripts\python infrastructure\scripts\e2e_deploy.py
docker compose -p rover-e2e --env-file backend\.env -f docker-compose.yml -f infrastructure\compose\e2e.override.yml down
```

## 16. Repository layout

```
frontend/              React + TypeScript + Vite app (Astryx design system)
backend/               FastAPI API, SQLAlchemy models, Alembic migrations, ARQ worker
deployment-engine/     Build detection, Dockerfile generation, container hardening, routing
infrastructure/
  docker/              Dockerfiles for api, worker, frontend
  traefik/             Gateway configuration
  compose/             Compose overrides (e2e stack)
  scripts/             e2e deploy check
  monitoring/          Optional Prometheus/Loki/Grafana (profile "monitoring")
scripts/               start-rover.ps1, stop-rover.ps1, start-tunnel.ps1, check-rover.ps1
docs/                  Architecture, security, database, build configuration, regions
docker-compose.yml     The platform
```
