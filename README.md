<div align="center">

# Rover

### Build. Deploy. Run.

**A self-hosted developer platform for deploying applications straight from Git.**

Connect a repository and Rover inspects it, builds it in isolation, runs it in a hardened container,
routes traffic to it, and gives you live logs, events, metrics and deploy history, all from one dashboard.

![Stage](https://img.shields.io/badge/stage-private%20beta-orange)
![Platform](https://img.shields.io/badge/platform-Windows%2011%20%2B%20WSL2-0078D6)
![Backend](https://img.shields.io/badge/backend-FastAPI-009688)
![Frontend](https://img.shields.io/badge/frontend-React%20%2B%20TypeScript-3178C6)
![Database](https://img.shields.io/badge/database-Turso%20(libSQL)-4FF8D2)
![Cost](https://img.shields.io/badge/running%20cost-%E2%82%B90-success)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

**[rover.riteshkr.xyz](https://rover.riteshkr.xyz)** · [Dashboard](https://app.riteshkr.xyz) · [API docs](https://api.riteshkr.xyz/api/docs) · [API health](https://api.riteshkr.xyz/api/health)

[Quick start](#quick-start) · [Architecture](#1-architecture) · [Deploy a repository](#9-deploying-a-repository) · [Security](#13-security-model) · [Troubleshooting](#12-troubleshooting)

</div>

---

> [!IMPORTANT]
> **Rover is in private beta and runs on a single Windows laptop.**
> It uses Docker Desktop for compute, Turso for data, and a named Cloudflare Tunnel for public access at
> **[rover.riteshkr.xyz](https://rover.riteshkr.xyz)**; deployed services get `https://<service>.riteshkr.xyz`.
> Without a domain it still runs on free Cloudflare Quick Tunnels (see [Public access](#8-public-access)).
>
> It is **not** production cloud hosting. There is no redundancy, the site is offline whenever the laptop is,
> and customer code executes on your machine. **Invite only people and repositories you trust.**

---

## Highlights

| | |
|---|---|
| **Git-native deploys** | Deploy from a GitHub repository (with auto-deploy on push) or any public Git URL |
| **Automatic build detection** | Detects runtime, package manager, root folder, and build/start commands, and shows the evidence for each suggestion |
| **Isolated, reproducible builds** | Images are built on a dedicated BuildKit builder capped in memory and CPU, behind the egress firewall; build-time secrets never land in image layers |
| **Fast redeploys** | An unchanged commit reuses its image (no build), and so does a change to a runtime-only variable (`SECRET_KEY`, `DATABASE_URL`, API keys); only build-time variables (`VITE_*`, `NEXT_PUBLIC_*`, names used in build commands) force a rebuild. Dependencies install in their own cached layer, so a code-only change skips `npm ci`; images reach Docker through a private registry that moves only new layers |
| **Hardened runtime** | Non-root, read-only filesystem, dropped capabilities, an init process for clean shutdown, resource limits and a dedicated network per service |
| **Egress firewall** | Customer apps and builds can reach the internet but not the host, private networks or cloud metadata; re-applied automatically after a Docker restart |
| **Zero-downtime safety** | Traffic switches only after a health check passes; a failed deploy leaves the previous version serving |
| **Full observability** | Live build, deploy and runtime logs, an audit trail of events, deploy history and container metrics |
| **Rover AI** | Groq-powered developer support assistant, opened from the **Ask AI** button on every dashboard page (a right-side drawer, closes with Esc) or as a full workspace at `/dashboard/assistant` with a history sidebar. Answers are grounded in Rover's docs and the user's own deployments, logs and settings through read-only tools, streamed, and laid out as Error summary / Root cause / Fix / Commands / Verify sections with copyable code. Conversations are saved and can be renamed or deleted ([docs/assistant.md](docs/assistant.md)) |
| **Operator alerts** | Every failed deploy, deploy warning and failed start/restart/stop of any user is emailed to `ALERT_INBOX`, with the user, service, commit and reason |
| **Rollbacks and redeploys** | Redeploy, roll back or cancel any deploy from its history |
| **Encrypted configuration** | Environment variables encrypted at rest with Fernet; `.env` import and bulk edit |
| **Separated control plane** | The API never runs customer code and has no Docker access |

## Supported runtimes

| Runtime | Build tooling |
|---|---|
| **Node.js** | npm, pnpm, yarn, bun |
| **Python** | pip, uv, poetry, pipenv (FastAPI, Flask and Django auto-detected) |
| **Go** | Native toolchain |
| **Rust** | Cargo |
| **Java** | Maven, Gradle |
| **Docker** | Your own `Dockerfile` |

Every service is a managed server process; Rover has no static hosting.

- **React, Vite, Vue, Angular, Astro, plain HTML:** a Node.js web service. Rover adds its production server
  (`node .rover/spa-server.mjs dist`), which serves the build output on `$PORT` with SPA fallback, MIME types,
  long-lived caching for hashed assets, `no-cache` HTML, gzip and graceful shutdown. Your repository gains no dependency.
- **Next.js:** always `next start` (or your `npm start`); `output: 'export'` is not required. Pick **Next.js** in the
  runtime list, or leave **Auto-detect**.
- **Django:** pick **Django** in the runtime list, or leave **Auto-detect**. Rover starts it with gunicorn, builds a
  bundled JavaScript front-end first (a `package.json` with a `build` script in `frontend/`, `client/`, `web/`, `ui/`,
  `static_src/`, `assets/` or the root), runs `collectstatic` when `STATIC_ROOT` is set, and warns in the build log when
  `ALLOWED_HOSTS` or `CSRF_TRUSTED_ORIGINS` leave out the service's address or the database is a SQLite file.
  The default start command is `python manage.py migrate --noinput && gunicorn <project>.wsgi`. No config file is
  needed; commands already declared in `railway.toml`, `railway.json`, `render.yaml` or a `Procfile` are used instead
  (Node.js is added to the Python image when those commands run `npm`, `pnpm` or `yarn`). When the settings require
  a signing key (`SECRET_KEY`, `DJANGO_SECRET_KEY`, ...) that is not set, Rover generates a random one, saves it as a
  secret under **Environment** and finishes the deploy with a warning; keys of outside services are never invented,
  and a missing one stops the deploy with the variable's name.
- **FastAPI / Flask** run on Python, **Express / Fastify / NestJS** on Node.js.

Ruby, PHP and other runtimes are detected but require a `Dockerfile`.

---

## Quick start

For readers who already have Docker Desktop and a Turso database ready:

```powershell
# 1. Configure
Copy-Item backend\.env.example  backend\.env
Copy-Item frontend\.env.example frontend\.env
notepad backend\.env                       # add Turso URL/token and secrets (see section 5)

# 2. Start the platform
powershell -ExecutionPolicy Bypass -File scripts\start-rover.ps1

# 3. (Optional) Expose it publicly
powershell -ExecutionPolicy Bypass -File scripts\start-tunnel.ps1 -UpdateEnv
```

Then open **http://localhost:8080**. Full setup instructions follow below.

---

## Table of contents

1. [Architecture](#1-architecture)
2. [Prerequisites](#2-prerequisites)
3. [Docker Desktop and WSL2](#3-docker-desktop-and-wsl2)
4. [Turso database](#4-turso-database)
5. [Configuration](#5-configuration)
6. [GitHub integration and sign-in](#6-github-integration-and-sign-in)
7. [Starting Rover](#7-starting-rover)
8. [Public access](#8-public-access)
9. [Deploying a repository](#9-deploying-a-repository)
10. [Operating services](#10-operating-services)
11. [Private beta controls](#11-private-beta-controls)
12. [Troubleshooting](#12-troubleshooting)
13. [Security model](#13-security-model)
14. [Backup and recovery](#14-backup-and-recovery)
15. [Development](#15-development)
16. [Repository layout](#16-repository-layout)
17. [License](#license)
18. [Author](#author)

---

## 1. Architecture

```mermaid
flowchart LR
    U([Browser]) -- "rover. / app. / api.riteshkr.xyz" --> CF1[Cloudflare Tunnel]
    V([Visitors]) -- "&lt;service&gt;.riteshkr.xyz" --> CF2[Cloudflare Tunnel]

    subgraph Laptop["Windows laptop · Docker Desktop (WSL2)"]
        direction LR
        subgraph CP["Control plane · no Docker access"]
            FE["frontend<br/>nginx: SPA + /api proxy"]
            API["api<br/>FastAPI control plane"]
            R[("redis<br/>build queue")]
        end
        subgraph RP["Build and runtime plane"]
            W["worker<br/>deployment engine"]
            B{{"rover-builder<br/>BuildKit · 3 GB / 2 CPU"}}
            RG[("rover-registry<br/>build images")]
            T["traefik<br/>gateway"]
            S["service containers<br/>(hardened)"]
            G["egress-guard<br/>firewall"]
        end
    end

    DB[("Turso (libSQL)<br/>all platform data")]

    CF1 --> FE --> API
    API --> DB
    API -- enqueue --> R --> W
    W --> DB
    W -- build --> B
    B -- push --> RG -- "pull new layers" --> S
    W -- run --> S
    W -- routes --> T
    CF2 --> T --> S
    G -. "no host / private / metadata" .-> S
    G -.-> B

    classDef user fill:#f5f5f5,stroke:#666666,color:#333333,stroke-width:2px
    classDef edge fill:#ffe6cc,stroke:#d79b00,color:#000000,stroke-width:2px
    classDef app fill:#dae8fc,stroke:#6c8ebf,color:#000000,stroke-width:2px
    classDef queue fill:#f8cecc,stroke:#b85450,color:#000000,stroke-width:2px
    classDef data fill:#d5e8d4,stroke:#82b366,color:#000000,stroke-width:2px
    classDef engine fill:#e1d5e7,stroke:#9673a6,color:#000000,stroke-width:2px
    classDef build fill:#fff2cc,stroke:#d6b656,color:#000000,stroke-width:2px
    classDef gateway fill:#b1ddf0,stroke:#10739e,color:#000000,stroke-width:2px
    classDef svc fill:#d5e8d4,stroke:#82b366,color:#000000,stroke-width:2px
    classDef guard fill:#f8cecc,stroke:#b85450,color:#000000,stroke-width:2px,stroke-dasharray:4 2

    class U,V user
    class CF1,CF2 edge
    class FE,API app
    class R queue
    class DB data
    class W engine
    class B,RG build
    class T gateway
    class S svc
    class G guard

    style Laptop fill:#fafafa,stroke:#666666,color:#333333,stroke-width:2px
    style CP fill:#eef4fb,stroke:#6c8ebf,color:#1f4e79,stroke-dasharray:5 5
    style RP fill:#f5eef8,stroke:#9673a6,color:#5b3a6b,stroke-dasharray:5 5
```

The API and worker never talk to each other directly: the API enqueues a job in Redis, and the worker,
the only component with Docker access, picks it up.

### Tech stack

| Layer | Technology |
|---|---|
| **Frontend** | React, TypeScript, Vite, served by unprivileged nginx 1.27 |
| **API** | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| **Worker** | Python 3.12, ARQ on Redis 7, Docker Engine with BuildKit |
| **Gateway** | Traefik v3 (file-provider routes written by the worker) |
| **Data** | Turso (hosted libSQL) |
| **AI** | Groq (`openai/gpt-oss-120b` by default) for Rover AI, called only from the API |
| **Edge** | Cloudflare Tunnel (named tunnel for the domain, Quick Tunnels as fallback) |
| **Monitoring** *(optional)* | Prometheus, Loki and Grafana via the `monitoring` Compose profile |

### Components

| Component | Responsibility | Runs as |
|---|---|---|
| **frontend** | React + TypeScript + Vite app served by nginx. Proxies `/api` to the API on the same origin so session cookies work | Container on `127.0.0.1:8080` |
| **api** | FastAPI control plane: authentication, GitHub integration, projects, services and deploy records, plus the Rover AI chat endpoint. Never runs customer code and has no Docker access | Container |
| **worker** | Deployment engine: clones, detects, builds with BuildKit, starts containers, health-checks, routes, and collects logs and metrics. **The only component with Docker access** | Container |
| **redis** | Build queue and worker heartbeats. Password-protected and bound to `127.0.0.1` | Container |
| **traefik** | Gateway for deployed services. Routes by host name, only after a health check passes | Container |
| **egress-guard** | Applies the egress firewall ([`scripts/harden-worker-host.sh`](scripts/harden-worker-host.sh)) in the Docker host and re-applies it within 60 s if it disappears | Privileged container, host network |
| **rover-builder** | BuildKit builder used for every customer build: `ROVER_BUILD_MEMORY` / `ROVER_BUILD_CPUS` caps, on the firewalled `rover-build` network. Created by the worker on first build | Container (`buildx_buildkit_rover-builder0`) |
| **rover-registry** | Private image registry on the `rover-build` network. The builder pushes each image there and Docker pulls only the layers it does not have, instead of receiving the whole image as a tarball. Password-protected (derived from `ROVER_SECRET_KEY`) so no build can read another service's image. Keeps each service's newest build; housekeeping frees the rest. Created by the worker on first build | Container on `127.0.0.1:5055` |
| **cloudflared** | Public access: a named tunnel for `riteshkr.xyz` (`compose.edge.yml`), or a temporary Quick Tunnel (`tunnel` profile) | Container |
| **Turso** | System of record: users, workspaces, projects, services, deployments, events, env-var metadata and Rover AI conversations | Hosted (free tier) |

### Deploy pipeline

```mermaid
flowchart LR
    A[Validate repository] --> B[Checkout source] --> C[Detect build] --> D[Build image]
    D --> E[Start container] --> F{Health check}
    F -- pass --> G[Switch gateway route] --> H[Live at public URL]
    F -- fail --> X[Stop deploy<br/>previous version keeps serving]

    classDef step fill:#dae8fc,stroke:#6c8ebf,color:#000000,stroke-width:2px
    classDef build fill:#fff2cc,stroke:#d6b656,color:#000000,stroke-width:2px
    classDef check fill:#ffe6cc,stroke:#d79b00,color:#000000,stroke-width:2px
    classDef ok fill:#d5e8d4,stroke:#82b366,color:#000000,stroke-width:2px
    classDef live fill:#82b366,stroke:#4d7a35,color:#ffffff,stroke-width:2px
    classDef bad fill:#f8cecc,stroke:#b85450,color:#000000,stroke-width:2px

    class A,B,C step
    class D,E build
    class F check
    class G ok
    class H live
    class X bad
```

Every step is recorded. If a step fails, the deploy stops with a clear reason and **the previous live
version keeps serving traffic**.

**What makes a deploy fast**

| | Effect |
|---|---|
| Same commit, build settings and build variables as an earlier deploy | That image is reused: no build at all |
| `package.json` and the lockfile are copied before the source | A code-only change reuses the installed `node_modules` layer: no reinstall, and the layer is not moved again |
| Package caches per workspace (npm, pnpm, yarn, Next.js compiler) | `npm ci --prefer-offline --no-audit --no-fund` installs from the cache; Next.js downloads its compiler once |
| Next.js build cache per service | `next build` recompiles only what changed |
| Build registry | Docker pulls only new layers (measured: 182 s → 68 s for an image of fresh layers; unchanged layers skipped) |

The first deploy of an app still downloads all of its packages, so its time depends on the internet connection.
Django and Python apps are checked on the service's public hostname before traffic switches: a release Django
answers with *400 Bad Request* never replaces the live one.

Further reading: [Architecture](docs/architecture.md) · [Security](docs/security.md) ·
[Database](docs/database.md) · [Build configuration](docs/build-configuration.md) · [Regions](docs/regions.md)

---

## 2. Prerequisites

| Requirement | Notes |
|---|---|
| **Windows 11 with WSL2** | Virtualisation must be enabled in BIOS |
| **Docker Desktop** | WSL2 backend. About 6 GB of a 12 GB machine is enough for Rover plus a few small services |
| **Turso account** | Free tier. Sign up with GitHub at [turso.tech](https://turso.tech); no card needed |
| **Git and PowerShell 5.1+** | Included with Windows 11 / Git for Windows |
| **GitHub account** *(optional)* | Needed for private repositories, auto-deploy on push and "Sign in with GitHub" |
| **Python 3.12, uv and Node.js 22** *(development only)* | Only for running the API and UI outside Docker (see [Development](#15-development)) |

No domain, credit card or paid cloud resources are required.

---

## 3. Docker Desktop and WSL2

1. Install Docker Desktop and enable **Use WSL 2 based engine** (*Settings → General*).
2. Store Docker data on a drive with enough space: *Settings → Resources → Advanced → Disk image location*
   (for example `D:\DockerDesktopWSL`).
3. *(Optional)* Cap WSL2 memory so Windows stays responsive. Create `%UserProfile%\.wslconfig`:

   ```ini
   [wsl2]
   memory=6GB
   processors=4
   ```

   Apply it with `wsl --shutdown`, then start Docker Desktop again.
4. Verify the installation:

   ```powershell
   docker version
   docker run --rm hello-world
   ```

---

## 4. Turso database

Rover stores all of its state in Turso and **will not start without it**. There is no local database fallback.

1. Install the Turso CLI inside WSL (run `wsl` from PowerShell), or use the web dashboard:

   ```bash
   curl -sSfL https://get.tur.so/install.sh | bash
   turso auth login
   turso db create rover
   turso db show rover --url          # libsql://rover-<you>.turso.io
   turso db tokens create rover       # long-lived auth token
   ```

2. Add the URL and token to `backend\.env` (see [Configuration](#5-configuration)).
3. Apply the schema once, and again after every update:

   ```powershell
   cd backend
   .venv\Scripts\python -m alembic upgrade head
   ```

   > The API container also runs `alembic upgrade head` automatically on startup.

---

## 5. Configuration

Create `backend\.env` and `frontend\.env` from the provided examples:

```powershell
Copy-Item backend\.env.example  backend\.env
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

### Required settings (`backend\.env`)

```ini
DATABASE_URL=libsql://rover-<you>.turso.io      # TURSO_DATABASE_URL is also accepted
TURSO_AUTH_TOKEN=<token>
ROVER_SECRET_KEY=<random>
ROVER_ENCRYPTION_KEY=<fernet key>
REDIS_PASSWORD=<random>
REDIS_URL=redis://:<same password>@localhost:6379/0
```

### Recommended for the private beta

See [Private beta controls](#11-private-beta-controls) for details.

```ini
SIGNUP_ALLOWLIST=you@example.com,friend@example.com
SERVICE_TUNNELS=true
MAX_CONCURRENT_BUILDS=1
```

### Optional settings

Every setting is documented inline in [`backend/.env.example`](backend/.env.example). The ones most often changed:

| Setting | Purpose |
|---|---|
| `APP_URL`, `API_URL`, `CORS_ORIGINS` | Public origin of the dashboard; used for e-mail links and OAuth redirects |
| `COOKIE_SECURE`, `ENFORCE_HTTPS` | Set both to `true` when serving over HTTPS |
| `TRUST_CLOUDFLARE_HEADERS` | Use `CF-Connecting-IP` as the visitor's address for rate limits and sessions. Enable only when all traffic arrives through Cloudflare; `compose.edge.yml` already sets it |
| `PLATFORM_ADMINS` | E-mails that can see the **Infrastructure** and **Administration** pages |
| `ALLOWED_GIT_HOSTS` | Git hosts that public URLs may point to (default: GitHub, GitLab, Bitbucket) |
| `EMAIL_BACKEND`, `SMTP_*`, `EMAIL_FROM` | `console` prints verification and reset links to the API log; set SMTP for real e-mail |
| `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_MAX_TOKENS`, `GROQ_TEMPERATURE` | Rover AI Assistant (server-side only; empty key = assistant off). See [docs/assistant.md](docs/assistant.md) |
| `ALERT_INBOX` | Operator alerts (comma-separated inboxes): failed deploys, deploy warnings and failed service actions of every user. Empty = off. Only Rover's own warnings count, not build output such as `npm WARN` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | "Sign in with Google" |
| `TURNSTILE_SECRET_KEY` | Adds a Cloudflare Turnstile challenge to sign-up and password reset (pair with `VITE_TURNSTILE_SITE_KEY`) |
| `ROVER_OCI_RUNTIME` | Sandboxed runtime for customer containers, e.g. `runsc` (gVisor) |
| `ROVER_BUILDER` / `ROVER_BUILD_MEMORY` / `ROVER_BUILD_CPUS` | Dedicated BuildKit builder (default `rover-builder` in compose) and its caps (`3g`, `2`); its network is behind the egress firewall |
| `ROVER_METER_BANDWIDTH` | Count bandwidth per service from Traefik's metrics (default `true`). Off = bandwidth shows "not metered" and never blocks deploys |
| `ROVER_BUILD_REGISTRY` / `ROVER_BUILD_REGISTRY_PORT` | Build registry container (default `rover-registry`) and its port on `127.0.0.1` (`5055`). Empty name = load each image as one tarball (slower) |
| `GITHUB_APP_SLUG` | The GitHub App's URL name (`rover-deploy`, as in `github.com/apps/rover-deploy`). A display name such as `Rover Deploy` is converted automatically |
| `ROVER_IPTABLES` | `iptables-nft` (default) or `iptables-legacy` for the `egress-guard` service |
| `CLOUDFLARE_TUNNEL_TOKEN` | Named tunnel for the permanent domain (`compose.edge.yml`) |
| `GRAFANA_ADMIN_PASSWORD` | Required by the `monitoring` profile |

---

## 6. GitHub integration and sign-in

Rover uses **two separate GitHub registrations**. Keep their IDs apart:

| | GitHub **OAuth App** | GitHub **App** |
|---|---|---|
| **Purpose** | "Sign in with GitHub" | Repository access, auto-deploy on push, commit statuses |
| **Settings** | `GITHUB_CLIENT_ID` (starts with `Ov23…`), `GITHUB_CLIENT_SECRET` | `GITHUB_APP_ID` (numeric), `GITHUB_APP_SLUG`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET` |
| **URLs** | Callback: `<APP_URL>/api/auth/oauth/github/callback` | Setup: `<APP_URL>/api/github/setup`<br>Webhook: `<APP_URL>/api/github/webhook` |

**GitHub App permissions:** Contents (read), Metadata (read), Commit statuses (read & write).
**Subscribed events:** Push, Installation.

After installing the app, open **Integrations** in Rover and confirm the account shows as *Connected*.
If anything is misconfigured, that page names the exact setting to fix.

> [!TIP]
> Public repositories work **without** the GitHub App. Choose *Public Git URL* when creating a service.

> [!NOTE]
> Quick Tunnel URLs change on every restart, so the GitHub callback, setup and webhook URLs must be
> updated each time. `scripts\start-tunnel.ps1` prints the exact values to paste.

---

## 7. Starting Rover

```powershell
cd D:\Desktop\Rover
powershell -ExecutionPolicy Bypass -File scripts\start-rover.ps1
```

The startup script:

- starts Docker Desktop if it isn't running
- validates `backend\.env`
- builds and starts `redis`, `api`, `worker`, `traefik` and `frontend`
- waits until every component reports healthy

Then open **http://localhost:8080**.

### Operational scripts

| Command | Purpose |
|---|---|
| `scripts\start-rover.ps1 -NoBuild` | Start without rebuilding images (faster) |
| `scripts\check-rover.ps1` | Health check across Docker, containers, API, Turso, Redis, worker heartbeat, tunnels and deployed apps |
| `scripts\stop-rover.ps1` | Stop the platform (data is preserved) |
| `scripts\stop-rover.ps1 -IncludeApps` | Also stop deployed services and their tunnels |
| `docker exec rover-egress-guard iptables-nft -S ROVER-EGRESS` | Show the egress firewall rules |

The **Infrastructure** page inside Rover (visible to `PLATFORM_ADMINS` only) shows the same live status: Turso latency and schema version,
queue depth, worker, Docker engine, memory available to Docker, running containers, active builds and
tunnel URL.

---

## 8. Public access

### Temporary URL (Cloudflare Quick Tunnel)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-tunnel.ps1 -UpdateEnv
```

This command:

- starts `cloudflared`, prints a URL such as `https://random-words.trycloudflare.com`, and verifies it reaches the Rover API
- with `-UpdateEnv`, writes the URL to `APP_URL` (used for e-mail links and sign-in redirects) and restarts the API and worker
- prints the GitHub and Google callback URLs you need to update

> [!WARNING]
> **Quick Tunnel limitations**
> - The URL is **temporary** and changes whenever the tunnel restarts (reboot, Docker restart,
>   `start-tunnel.ps1 -Restart`). Share the new URL after each change.
> - Quick Tunnels carry no uptime guarantee and are intended for testing.
> - When the laptop sleeps or shuts down, Rover and every deployed service go offline.

### Permanent hostname (named tunnel)

Rover ships a named-tunnel overlay for **riteshkr.xyz**:

- `rover.`, `app.` and `api.riteshkr.xyz` for the platform
- `<service>.riteshkr.xyz` for each deployed service

Full setup (DNS cleanup, tunnel token, public hostnames, OAuth callbacks), commands, tests and
troubleshooting are in [docs/CUSTOM_DOMAIN.md](docs/CUSTOM_DOMAIN.md). In short:

```powershell
# after adding CLOUDFLARE_TUNNEL_TOKEN to backend/.env
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml up -d --build
```

---

## 9. Deploying a repository

1. Sign in and go to **Services → New service**.
2. Every service is a web service: a server listening on `$PORT` (front-end builds included, see above).
3. Select a GitHub repository and branch (the most recently updated repositories are listed first), or paste a
   public Git URL.
4. Rover inspects the repository and proposes the root folder, runtime, package manager, and build and
   start commands, **with the evidence for each suggestion**. Override anything; your changes are kept.
5. Add environment variables, or paste a `.env` file using **Import .env** or **Bulk edit**.
   Every value is stored as a secret: encrypted at rest and never displayed again after saving (the eye button
   shows what you typed before you save). Enter a new value to replace one.
6. Review and click **Create and deploy**. The page streams the build live.

**Instance size.** The Free plan gives each service **750 MB of memory and 1 vCPU**; the Pro plan gives **2.5 GB and 2 vCPU**. Memory is a cap, not a
reservation: keep the plans' totals within what Docker Desktop's WSL2 VM has (raise it in `.wslconfig` before
raising memory limits). A platform admin can change
the plan's limits (`PUT /api/admin/plans/free/entitlements`); they apply on each service's next deploy. A CPU limit
above the worker's CPU count is lowered to that count (with a warning in the deploy log) instead of failing the deploy.

**Bandwidth.** Every 30 seconds the worker reads Traefik's Prometheus counters (`docker exec rover-traefik wget
http://127.0.0.1:8082/metrics`) and records the request and response bytes each service served since the last read.
Only traffic through the Rover edge counts, not the app's own outbound calls. When a workspace uses up its monthly
bandwidth, new deploys are blocked until the period resets; running services keep serving. The first read after a
worker restart is only a baseline, so traffic from the 30 seconds before a restart is not counted.

Once live, the service page shows its public URL: `https://<service>.riteshkr.xyz` with the domain overlay
(`compose.edge.yml`). Without a domain and with `SERVICE_TUNNELS=true`, it is a temporary
`trycloudflare.com` address and is labelled as such.

> [!IMPORTANT]
> Your application **must listen on `0.0.0.0:$PORT`**. Frontend dev-server ports (such as Vite's 5173)
> are never used in deployment.

Every service also receives `ROVER_EXTERNAL_HOSTNAME` (e.g. `myapp.riteshkr.xyz`) and `ROVER_EXTERNAL_URL`, like
Render's `RENDER_EXTERNAL_HOSTNAME`. A Django app can allow its own address with them:

```python
ALLOWED_HOSTS = [os.getenv("ROVER_EXTERNAL_HOSTNAME", "localhost")]
CSRF_TRUSTED_ORIGINS = [os.getenv("ROVER_EXTERNAL_URL", "http://localhost")]
```

---

## 10. Operating services

### Service dashboard

| Tab | What it shows |
|---|---|
| **Logs** | Build, Deploy and Runtime streams with search, level and time filters, pause/resume, copy and download |
| **Events** | Every deploy step plus changes to settings, environment, domains, restarts and stops, with the user who made each one |
| **Deploys** | History with commit, trigger, status and duration; open logs, redeploy, roll back or cancel |
| **Metrics** | CPU, memory, network, restarts and health, sampled from the container every 30 seconds |

**Actions:** *Restart*, *Stop*, *Start* (when stopped), and *Deploy* (builds the latest commit).

**While a deploy runs**, a banner at the top of every tab shows the current step (queued, preparing, building,
starting the new version) with a progress bar and a **View logs** button, and the log viewer's footer shows a
spinner with the same step. The log viewer's *Streaming logs* label only means new log lines are arriving; the
service is live once the deploy reaches *Live*. The previous version keeps serving until then.

### From the command line

```powershell
docker compose --env-file backend\.env logs -f worker      # build and deploy activity
docker compose --env-file backend\.env logs -f api         # control plane
docker ps --filter "name=rover-svc-"                       # running deployed services
```

---

## 11. Private beta controls

Because customer code runs on your laptop, access should be tightly restricted.

| Setting | Effect |
|---|---|
| `REPOSITORY_POLICY=authorized` (default) | Users build public Git URLs and the GitHub repositories **their own** GitHub App installation grants. Checked live with GitHub at service creation and again before every clone. See [GitHub integration](#6-github-integration-and-sign-in) |
| `REPOSITORY_POLICY=allowlist` + `TRUSTED_REPOS=owner,owner/repo` | Optional lockdown for self-hosting: builds are additionally limited to these owners/repositories (an empty list then allows nothing). It narrows access; it never grants access to a repository the user's installation cannot read |
| `SIGNUP_ALLOWLIST=a@x.com,@team.org` | Only these e-mail addresses or domains can create accounts, whether by password, GitHub or Google |
| `MAX_CONCURRENT_BUILDS=1` | One image build at a time; others wait in the queue |
| `BUILD_TIMEOUT_SECONDS=1800` | Builds are terminated after this duration |
| `SERVICE_TUNNELS=true` | Each live service gets its own temporary public URL |

The Infrastructure page shows whether sign-up is open and which repository policy applies.
A leftover `TRUSTED_REPOS` is ignored (and logged at start-up) unless `REPOSITORY_POLICY=allowlist`.

---

## 12. Troubleshooting

| Symptom | Cause and resolution |
|---|---|
| *"No Rover worker is online in Local worker"* | The worker or Redis is down, or the API holds an outdated Redis password. Run `scripts\check-rover.ps1`, then restart with `scripts\start-rover.ps1 -NoBuild` |
| Startup fails with *"DATABASE_URL must be a Turso URL"* | `backend\.env` is incorrect, **or** your shell has a stale `DATABASE_URL` / `ROVER_DISABLE_DOTENV`. Clear them with `Remove-Item Env:DATABASE_URL, Env:ROVER_DISABLE_DOTENV -ErrorAction SilentlyContinue` |
| *"Rover's GitHub connection has no access to owner/repo"* | The repository is not granted to the connected GitHub App installation. Open Integrations > Configure, add the repository on GitHub, then press Refresh in the repository picker |
| *"is not allowed by this Rover installation's repository policy"* | The operator set `REPOSITORY_POLICY=allowlist`. Add the owner to `TRUSTED_REPOS` or switch back to `authorized` |
| Tunnel prints no URL | Cloudflare rate-limits Quick Tunnels. Wait a minute, then run `start-tunnel.ps1 -Restart` |
| Public URL stopped working | The tunnel restarted with a new URL. Run `start-tunnel.ps1` to print it; service URLs update automatically on the service page |
| Deploy fails at the health check | The app must listen on `0.0.0.0:$PORT` and respond on the health-check path (default `/`) |
| *"Outdated Optimize Dep"* in development | Vite rebuilt its dependency cache. Hard-refresh (Ctrl+Shift+R) or restart with `npm run dev -- --force` |
| "Sign in with GitHub" fails after a tunnel restart | Update the OAuth callback URL printed by `start-tunnel.ps1` |
| **Connect GitHub** opens a GitHub *404* | `GITHUB_APP_SLUG` must be the app's URL name (`github.com/apps/<slug>`). Rover converts a display name, but check the value after renaming the app |
| Other users see *"is a private GitHub App"* | Make the app public: GitHub → Settings → Developer settings → GitHub Apps → your app → Advanced → **Make public** |
| *"Could not determine the runtime"* | Choose **Auto-detect**, **Next.js**, **Django** or a runtime in the service settings and redeploy. An `auto` runtime always takes the detected one |
| App behind the domain shows *ERR_TOO_MANY_REDIRECTS* | The app redirects to HTTPS but saw `http`. Traefik trusts `X-Forwarded-Proto` only from the edge network (`forwardedHeaders.trustedIPs` in `infrastructure/traefik/traefik.yml`, `172.22.0.0/16`); if `rover_rover-edge` was recreated with another subnet, update that value |
| Service URLs answer Traefik's *404* after a rebuild | The stack was started without `compose.edge.yml`, so routes were written for `localhost`. Always rebuild with `-f docker-compose.yml -f compose.edge.yml` |
| Django deploy fails with *"answers 400 Bad Request"* | The app's `ALLOWED_HOSTS` leaves out the service's address. Read it from the environment (see `ROVER_EXTERNAL_HOSTNAME` above) |
| Dashboard shows *530* errors | Cloudflare cannot reach the tunnel, usually a dropped internet connection. It reconnects on its own; check `docker logs rover-edge-tunnel-1` |
| Sign-in fails with *"couldn't complete sign-in"* and the API logs `Hrana: http error: timed out` | The Turso database is unreachable from this machine (outage or network). Retry when `curl https://<db>.turso.io/health` answers |
| All Rover containers are gone, or a build stops with *"failed to receive status: rpc error ... EOF"* | Docker Desktop updated or restarted and the engine went away mid-build. Wait until `docker info` answers, then rebuild with `docker compose --env-file backend\.env -f docker-compose.yml -f compose.edge.yml up -d --build`. Platform data lives in Turso, so nothing is lost; the first build after a reset is slow because the build cache is empty |
| `api` shows *unhealthy* for a minute or two after start | Its first health checks time out while it connects to Turso and runs migrations. It turns *healthy* by itself once `/api/health` answers 200 |
| Rover AI says *"not set up on this installation yet"* | `GROQ_API_KEY` is empty in `backend\.env`. Set it and rebuild the `api` container |

---

## 13. Security model

### Controls in place

**Customer containers**
- Run as a non-root user with a read-only filesystem, with an init process so they stop cleanly on SIGTERM
- All Linux capabilities dropped; `no-new-privileges` enforced
- Memory, CPU, PID and file-handle limits
- Log rotation
- A dedicated Docker network per service (bridge `rvr<hash>`)
- Egress firewall: no access to the host, private ranges (RFC1918, CGNAT, loopback), cloud metadata or Traefik's metrics; public internet allowed
- Never privileged and never given the Docker socket
- Health checks do not follow redirects; old containers get a grace period before they stop

**Builds**
- Build-time environment variables are passed as BuildKit secrets and never written into image layers
- Run on the dedicated `rover-builder` (default 3 GB / 2 CPUs) whose network is behind the same egress firewall
- Images go through `rover-registry`, which requires a password build steps never see, so a build cannot read another service's image
- Old images and build cache are pruned (`IMAGE_RETENTION`, hourly housekeeping)

**Control-plane isolation**
- The API has no Docker access
- Customer networks cannot reach the API, the worker or Turso credentials

**API**
- Every tenant route checked for cross-tenant access by an automated test
- Login limited per IP and per account (20 attempts per 15 minutes); CSRF header on state-changing requests
- `X-Forwarded-For` is trusted only from Docker's private address ranges, so a visitor cannot forge the client IP used for rate limits and sessions
- Request bodies capped (1 MiB, 25 MiB for the GitHub webhook); signed webhooks, redeliveries do not rebuild
- Log streams re-check the session every 15 s; unverified custom-domain claims expire after 24 h
- Secrets printed by an app are masked in its runtime logs

**Rover AI**
- The Groq key stays on the server; the browser talks only to Rover's API
- The assistant works through read-only tools scoped to the workspaces the signed-in user belongs to; it cannot deploy or change settings, and sees environment-variable names but never their values
- Conversations are stored per user and are visible to no one else

**Infrastructure and data**
- Redis requires a password and listens only on `127.0.0.1`
- Environment-variable values encrypted at rest (Fernet); session tokens stored hashed; passwords hashed with Argon2

### Known limitations

These are the reasons Rover is an invite-only beta:

| Limitation | Implication |
|---|---|
| **Shared kernel** | Containers share the laptop's kernel. Docker isolation is not a security boundary against hostile code; gVisor or microVMs would be required. Restrict who can sign up (`SIGNUP_ALLOWLIST`) or what can be built (`REPOSITORY_POLICY=allowlist`) if you do not trust your users |
| **Egress firewall is host-level** | It lives in the Docker host's kernel and is kept there by `egress-guard`. If that container is stopped, a Docker restart leaves customer apps unfiltered until it runs again |
| **Sign-up reveals existing e-mails** | Registering an address that already has an account says so |
| **Public tunnel URLs** | Anyone who has a Quick Tunnel URL can reach that service |
| **Single machine** | No redundancy, no backups of running services and no uptime guarantee |

---

## 14. Backup and recovery

| Asset | Strategy |
|---|---|
| **Database** | Turso keeps point-in-time history on the free tier. Export a copy from WSL with `turso db shell rover .dump > rover-backup.sql`. To copy into another Turso database, see [docs/database.md](docs/database.md#copy-data-between-turso-databases) |
| **Configuration** | Back up `backend\.env` and `frontend\.env` to a private location. They contain secrets and must never be committed |
| **Deployed services** | Rebuilt from Git; images and containers can be recreated at any time with **Deploy** |
| **Lost Docker data** (reinstall or reset) | Run `scripts\start-rover.ps1`. All platform state lives in Turso, so only images need rebuilding |

---

## 15. Development

### Local development with hot reload

Run the UI and API natively while Redis, the worker and Traefik run in Docker:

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

# Redis, worker and gateway
docker compose --env-file backend\.env up -d redis worker traefik
```

### Test suite

The backend suite runs against a throwaway local libSQL file in a temp directory and **never touches Turso**.

```powershell
# Backend and deployment engine
cd backend;  .venv\Scripts\python -m pytest tests ..\deployment-engine\tests

# Frontend
cd frontend; npm test; npm run typecheck; npm run lint; npm run build

# Compose configuration
docker compose --env-file backend\.env config --quiet

# Real Docker builds of Go, Rust and Java samples
python deployment-engine\scripts\smoke_runtimes.py

# Build, run (production hardening) and HTTP-check sample apps for every supported framework
# (Express/pnpm/yarn/bun, NestJS, Next.js, Nuxt, Remix, Vite, Astro, FastAPI, Flask, Django, Pipenv, Go, Java, Spring Boot, Rust).
# Set FWVERIFY_BUILDER=rover-builder to build on the production builder. Cleans up after itself.
backend\.venv\Scripts\python deployment-engine\scripts\verify_frameworks.py [sample ...] [--json out.json]
```

### End-to-end deploy check

Runs on a separate container stack against the same Turso database and removes its own test records afterwards:

```powershell
docker compose -p rover-e2e --env-file backend\.env -f docker-compose.yml -f infrastructure\compose\e2e.override.yml up -d
backend\.venv\Scripts\python infrastructure\scripts\e2e_deploy.py
docker compose -p rover-e2e --env-file backend\.env -f docker-compose.yml -f infrastructure\compose\e2e.override.yml down
```

### Claude Code agents (optional)

[`.claude/`](.claude) holds a [Claude Code](https://claude.com/claude-code) setup for working on this repository. Rover does not need it to run.

- `/team <goal>` takes a feature or fix through audit, your approval, build, independent QA and a log entry.
- `/meeting <agenda>` has the agents discuss a topic, asks you to decide, and plays the meeting back as an HTML page. It uses the browser's voice unless `GOOGLE_TTS_API_KEY` is set in your shell, in which case the lines are sent to Google Text-to-Speech.
- A guard hook ([`team-guard.mjs`](.claude/hooks/team-guard.mjs), needs Node.js) blocks access to `.env` files and writing secrets, and asks before pushes, deploys and destructive commands. It matches patterns; it is not a sandbox.

---

## 16. Repository layout

```
.
├── frontend/               React + TypeScript + Vite app (Astryx design system)
├── backend/                FastAPI API, SQLAlchemy models, Alembic migrations, ARQ worker, Rover AI (app/assistant)
├── deployment-engine/      Build detection, Dockerfile generation, container hardening, routing
├── infrastructure/
│   ├── docker/             Dockerfiles for api, worker and frontend
│   ├── traefik/            Gateway configuration
│   ├── compose/            Compose overrides (e2e stack)
│   ├── scripts/            End-to-end deploy check
│   └── monitoring/         Optional Prometheus / Loki / Grafana (profile "monitoring")
├── scripts/                start-rover.ps1, stop-rover.ps1, start-tunnel.ps1, check-rover.ps1
├── docs/                   Architecture, security, database, build configuration, regions, Rover AI, audit reports
├── benchmarks/             HTTP load-test results (autocannon)
├── .claude/                Claude Code agents, skills and guard hook (optional)
├── docker-compose.yml      Platform definition
└── compose.edge.yml        Named-tunnel overlay for the public domain
```

### Further documentation

| Document | Covers |
|---|---|
| [PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) | What Rover is and how the pieces fit together |
| [PROJECT_LIFECYCLE.md](docs/PROJECT_LIFECYCLE.md) | Suspending, resuming and deleting a project |
| [architecture.md](docs/architecture.md) | Control plane, build plane and runtime agent |
| [security.md](docs/security.md) | What is hardened today and what public hosting would still require |
| [database.md](docs/database.md) | Turso setup, the custom dialect, tests and moving data between databases |
| [build-configuration.md](docs/build-configuration.md) | Build detection rules, monorepo folders and overrides |
| [CUSTOM_DOMAIN.md](docs/CUSTOM_DOMAIN.md) | Named Cloudflare Tunnel and DNS setup |
| [regions.md](docs/regions.md) | Deployment regions and how one becomes deployable |
| [launch-checklist.md](docs/launch-checklist.md) | Checks before inviting users |
| [assistant.md](docs/assistant.md) | Rover AI: configuration, tools, where it appears in the UI, storage and tests |
| [audit/](docs/audit/ROVER_AUDIT_REPORT.md) | Platform audit: security, performance, framework compatibility, test coverage and production readiness |

---

## License

Copyright 2026 Ritesh Kumar.

Licensed under the [Apache License, Version 2.0](LICENSE). You may use, modify and distribute Rover
under its terms; it is provided "as is", without warranties or conditions of any kind.

---

## Author

Built by **Ritesh Kumar**.

[![GitHub](https://img.shields.io/badge/GitHub-RiteshKumar2e-181717?logo=github)](https://github.com/RiteshKumar2e)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-riteshkumar--tech-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/riteshkumar-tech/)
[![Portfolio](https://img.shields.io/badge/Portfolio-riteshkr.info-2E44D6?logo=googlechrome&logoColor=white)](https://riteshkr.info/)
[![Email](https://img.shields.io/badge/Email-riteshkumar90359%40gmail.com-EA4335?logo=gmail&logoColor=white)](mailto:riteshkumar90359@gmail.com)

---

<div align="center">

**Rover** · Self-hosted deploys, from Git to live in one click · [rover.riteshkr.xyz](https://rover.riteshkr.xyz)

</div>