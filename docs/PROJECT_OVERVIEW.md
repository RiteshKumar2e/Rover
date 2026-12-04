# Rover: how it works

Rover is a self-hosted platform for deploying apps straight from Git, similar in spirit to Render, Railway or Heroku. You connect a GitHub repository, and Rover builds it, runs it in a secure container, gives it a public HTTPS address and shows live logs. It runs entirely on one Windows laptop, and the public site is **https://rover.riteshkr.xyz**.

This document explains what Rover does, how it is built, and why each technology was chosen. You don't need to read the code to follow it.

---

## 1. What a user can do

1. **Sign up** with email and password, or with GitHub or Google. Email accounts confirm their address with a 6-digit code, and every Google sign-in also needs a code sent by email.
2. **Create a project.** A project is a folder that groups related services.
3. **Add a service** by picking a GitHub repo and branch. Rover inspects the repo, works out what kind of app it is (Node, Python and so on) and proposes build and start commands, showing why it chose each one.
4. **Deploy.** Rover builds the code into a container image, starts it, checks that the app answers (a "health check"), and only then marks it **Live** at `https://<service>.riteshkr.xyz`.
5. **Watch it** through live build, deploy and runtime logs, CPU and memory metrics, deploy history, and rollback to an earlier deploy.
6. **Manage it.** You can restart, stop and start a service; add environment variables and secrets; add custom domains; and suspend or resume a whole project.

---

## 2. The big picture

```
                         Internet
                            │  https://rover.riteshkr.xyz, https://<service>.riteshkr.xyz
                            ▼
                    ┌──────────────────┐
                    │    Cloudflare    │  DNS, HTTPS certificates, bot check (Turnstile)
                    └────────┬─────────┘
                             │  encrypted tunnel (the laptop dials out; no open ports)
┌────────────────────────────┼──────────────── the laptop (Docker Desktop) ─────────────┐
│                            ▼                                                           │
│                    cloudflared (edge-tunnel)                                           │
│              ┌─────────────┴──────────────┐                                            │
│              ▼                            ▼                                            │
│   frontend (nginx + React app)     traefik (gateway) ──► each deployed service         │
│              │ /api                                      (its own hardened container)  │
│              ▼                                                                         │
│   api (FastAPI) ──── Redis (job queue) ────► worker (builds + runs containers)         │
│        │                                         │                                     │
└────────┼─────────────────────────────────────────┼─────────────────────────────────────┘
         ▼                                         ▼
   Turso (cloud database)                    Docker Engine / BuildKit
```

**In short:**
- The **frontend** is the website and dashboard people see.
- The **API** is the brain. It checks who you are, saves everything to the database, and hands heavy work to the worker.
- The **worker** does the heavy lifting: cloning repos, building images, starting and stopping containers, collecting logs and metrics.
- **Redis** is the to-do list between the API and the worker.
- **Traefik** directs `<service>.riteshkr.xyz` to the right container.
- The **Cloudflare Tunnel** makes the laptop reachable from the internet without opening any ports.
- **Turso** stores all the data in the cloud.

---

## 3. Technologies and why each was chosen

### Frontend (what users see)

| Technology | What it does in Rover |
|---|---|
| **React 19 + TypeScript 7** | Builds the website and dashboard; TypeScript catches mistakes before they ship |
| **Vite 8** | Fast development server and production build |
| **Astryx design system** | Ready-made, accessible UI components (buttons, tables, dialogs, menus) with a custom Rover theme for light and dark mode |
| **TanStack Query** | Fetches data from the API, caches it and keeps it fresh (for example, polling while a deploy runs) |
| **React Router 7** | Page navigation |
| **React Hook Form + Zod** | Forms and validation (sign-up, settings) |
| **three.js** | The 3D "how a deploy flows" drawing on the home page (loaded only when needed, with a plain SVG fallback) |
| **lucide-react** | Icons |
| **nginx** | Serves the built website in production and passes `/api` requests to the backend |

### Backend (the server)

| Technology | What it does in Rover |
|---|---|
| **Python + FastAPI** | The REST API, plus WebSocket for live logs |
| **SQLAlchemy + Alembic** | Talks to the database; Alembic applies database changes ("migrations") safely |
| **Turso (libSQL)** | Cloud SQLite-compatible database that holds all data |
| **Redis + ARQ** | Job queue: the API puts work on it, the worker picks it up (one queue per region) |
| **Argon2** | Password hashing (passwords are never stored in plain text) |
| **cryptography (Fernet)** | Encrypts secrets such as environment variables and OAuth tokens before they are saved |
| **httpx** | Calls external services (GitHub, Google, Cloudflare Turnstile) |
| **SMTP (Gmail)** | Sends emails: verification codes, sign-in codes, password resets |

### Build and run engine (`deployment-engine/`)

A separate Python package used by the worker:

| Part | What it does |
|---|---|
| `runtimes/detect.py` | Reads the repo and works out the runtime, package manager, root folder and commands, with the evidence for each guess |
| `builders/dockerfile_gen.py` | Generates a Dockerfile when the repo doesn't have one |
| `orchestration/docker_runtime.py` | Runs Docker commands: build (BuildKit), run, stop, start, inspect, logs, stats |
| `security/profile.py` | The hardening applied to every container (see section 7) |
| `routing/traefik.py` | Writes the Traefik route file for each live service |

**Supported runtimes:** Node.js (npm, pnpm, yarn, bun), Python (pip, uv, poetry, pipenv; FastAPI, Flask and Django detected), Go, Rust, Java (Maven, Gradle), and any app with its own `Dockerfile`. There is no static hosting: front-end builds (React, Vite, plain HTML) run as Node.js web services on Rover's SPA server, and Next.js runs with `next start`.

### Infrastructure

| Technology | What it does in Rover |
|---|---|
| **Docker Desktop + WSL2** | Runs every part of Rover, and every deployed app, as containers on Windows |
| **Docker Compose** | Starts the whole platform with one command (`docker-compose.yml`, plus `compose.edge.yml` for the public domain) |
| **Traefik** | Gateway that sends `<service>.riteshkr.xyz` to the right container; unknown names get a 404 |
| **Cloudflare** | Domain DNS, free HTTPS certificates, the tunnel, and Turnstile bot protection |
| **Prometheus, Loki, Grafana** (optional) | Extra monitoring dashboards (the `monitoring` profile) |

### Testing and quality

| Tool | Used for |
|---|---|
| **pytest** | Backend tests (about 150): auth, deploys, permissions, suspend/resume, domains and more. They run on a throwaway database, never on the real one |
| **Vitest + Testing Library** | Frontend tests (about 60): pages, forms, dialogs, log viewer |
| **Playwright** | Screenshots and visual checks of pages in a real browser (Edge) |
| **Graphify** | Builds a knowledge graph of the codebase for faster navigation and review |

---

## 4. How a deploy works, step by step

1. **You click Deploy.** The API checks your permissions, your plan limits, that the repo is on the trusted list, and that a worker is online for the chosen region.
2. **The API records a deployment** (status `queued`) and puts a job on Redis. If Redis can't accept the job, the deploy fails immediately with a clear message ("The build did not start") instead of hanging.
3. **The worker picks up the job** (`preparing`). It clones the repo at the exact commit.
4. **Detection:** it confirms the runtime and commands, generating a Dockerfile if needed.
5. **Build** (`building`): Docker BuildKit builds the image. Every log line streams to the database, with secrets masked.
6. **Deploy** (`deploying`): the worker starts a new hardened container on the service's private network.
7. **Health check:** it calls the app on its port (for example `GET /`) until the app answers, for up to 2 minutes.
8. **Live:** only after a passing health check does Traefik get a route to the new container. The previous container is retired, so there's no downtime and a broken build never replaces a working one.
9. **Afterwards**, a "runtime sweep" runs every 30 seconds to collect logs, CPU and memory, and to notice whether the app crashed.

You watch all of this live: the browser opens a WebSocket and receives new log lines as they are written.

**Deploy statuses:** `queued → preparing → building → deploying → live`, or `failed`, `cancelled`, or `superseded` (replaced by a newer deploy).

---

## 5. Public domain: riteshkr.xyz

- The domain's DNS is on **Cloudflare**.
- A **named Cloudflare Tunnel** connects Cloudflare to the laptop. The laptop dials out to Cloudflare, so no router ports are opened and the home IP stays hidden.
- Tunnel routes:

| Hostname | Goes to |
|---|---|
| `rover.riteshkr.xyz` | The website and dashboard (nginx, which also forwards `/api`) |
| `app.riteshkr.xyz` | Same app |
| `api.riteshkr.xyz` | The API directly |
| `*.riteshkr.xyz` | Traefik, so every deployed service is `<service>.riteshkr.xyz` |

- Cloudflare handles HTTPS. Behind the tunnel, Traefik serves plain HTTP (`EDGE_TLS_TERMINATED=true`).
- Names like `rover`, `app`, `api`, `www`, `admin` and `docs` are reserved, so nobody can take them for a service.
- The tunnel token lives only in `backend/.env`, which is never committed to Git.

Full setup: [CUSTOM_DOMAIN.md](CUSTOM_DOMAIN.md).

---

## 6. Accounts and sign-in

| Method | How it works |
|---|---|
| **Email + password** | Password hashed with Argon2. After sign-up, a 6-digit code is emailed and a popup asks for it (the email also has a one-click link). Deploying requires a verified email |
| **Google** | Standard OAuth with PKCE. **Every** Google sign-in also needs a 6-digit code emailed to the account. Until it's entered, there is only a short-lived, encrypted "pending" cookie and no session |
| **GitHub** | OAuth sign-in. The GitHub App also gives Rover read access to chosen repos and triggers auto-deploy on `git push` |

**Codes:**
- valid for 10 minutes, and each works only once;
- 5 wrong tries, then a new code is needed;
- "Resend" works once a minute;
- the code is never in the email subject or the inbox preview.

**Sessions:** a random token stored hashed in the database, sent as an `HttpOnly`, `Secure`, `SameSite` cookie.

**Emails:** branded HTML template (navy header with a green glow, white card, dark footer) plus a plain-text version. Template code: `backend/app/services/email_templates.py`.

**Bot protection on public forms** (sign-up, password reset, contact):
- **Cloudflare Turnstile.** The API verifies every token with Cloudflare and accepts it only for the right form (its "action") and the right website (its "hostname").
- A hidden **honeypot** field catches simple bots.
- **Rate limits.**

---

## 7. Security, in plain words

- **Every deployed app runs in a locked-down container:**
  - it doesn't run as root;
  - its filesystem is read-only;
  - its Linux capabilities are removed;
  - it has memory and CPU limits;
  - it has its own private network, so apps can't reach each other or the platform.
- **Secrets** (environment variables, tokens) are encrypted before being saved and are masked in logs.
- **Each user builds only their own repositories.** A GitHub repository can be built only if the user's own GitHub App installation grants it (checked live with GitHub, and again before every clone with a token that can read only that one repository). Public Git URLs work for anyone. An operator can additionally lock builds to a `TRUSTED_REPOS` list with `REPOSITORY_POLICY=allowlist`. See [GITHUB_INTEGRATION.md](GITHUB_INTEGRATION.md).
- **Permissions:** organizations have `owner`, `admin` and `member` roles. People from other organizations get "not found", so they can't even confirm that a resource exists.
- **Audit log:** important actions (sign-in, deploy, delete, suspend and so on) are recorded.
- **HTTPS everywhere** on the public domain, with HSTS and secure cookies.
- **Nothing is exposed on the laptop:** the Docker socket is only available to the worker and is never reachable from the internet.

More: [security.md](security.md).

---

## 8. Project suspend and resume

From Project Settings → **Danger zone**:

- **Suspend** stops every running service in the project with a real `docker stop`, confirmed with `docker inspect`. Their URLs go offline. Nothing is deleted: containers, images, settings, environment variables, history and logs all stay.
- **Resume** starts only the services that were running before and marks each one **Live** only after its health check passes. Services that were already stopped stay stopped.
- **Delete** requires typing the project's exact name, and is refused while the project still has services.
- It also copes with:
  - double clicks and two people clicking at once;
  - the worker being offline;
  - partial failures, with a "Retry" button.

More: [PROJECT_LIFECYCLE.md](PROJECT_LIFECYCLE.md).

---

## 9. Where the data lives

| Data | Stored in |
|---|---|
| Users, organizations, projects, services, deploys, logs, metrics, audit | **Turso** (cloud database) |
| Job queue, rate-limit counters, worker heartbeats | **Redis** (on the laptop) |
| Built images and running containers | **Docker** (on the laptop) |
| Secrets (database token, OAuth secrets, tunnel token, SMTP password) | `backend/.env` on the laptop, never in Git |

Database changes always go through **Alembic migrations**, and the API applies them automatically when it starts.

---

## 10. Folder structure

```
Rover/
├── frontend/            React website + dashboard (src/pages, src/features, src/components)
│   └── public/email/    Images used in emails (header, icons)
├── backend/             FastAPI API and the worker
│   ├── app/api/routes/  API endpoints (auth, projects, services, deploys, domains, ...)
│   ├── app/services/    Business logic (deploys, project lifecycle, emails, quotas, regions)
│   ├── app/workers/     The worker: build + deploy pipeline, log streaming, runtime sweep
│   ├── app/models/      Database tables
│   ├── migrations/      Alembic database migrations
│   └── tests/           Backend tests
├── deployment-engine/   Detection, Dockerfile generation, Docker control, container hardening
├── infrastructure/      Dockerfiles, Traefik config, monitoring
├── docs/                Documentation (this file and the others)
├── docker-compose.yml   The platform
└── compose.edge.yml     Public domain overlay (Cloudflare Tunnel + public settings)
```

---

## 11. Running it

```powershell
# from D:\Desktop\Rover. Starts or updates everything; after a code change, only the changed parts rebuild.
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml up -d --build
```

For local development with hot reload:
```powershell
cd backend;  .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
cd frontend; npm run dev        # http://localhost:5173
```

---

## 12. Honest limitations

- **One laptop is the whole server.** If the internet goes off, or the laptop sleeps or shuts down, every site goes offline. They come back automatically when the internet and Docker are back. Moving to a small cloud VM would remove this.
- **Shared machine.** Customer code runs on the same machine as the platform. Containers are isolated and hardened, but not on separate servers, which is why only trusted repos are allowed.
- **Free-tier limits:** Cloudflare's free plan covers one level of subdomains (`a.riteshkr.xyz`, not `a.b.riteshkr.xyz`), and Turso's free tier has storage and request limits.
- **Early stage.** Plans and quotas shown on the site are proposals.

---

## 13. Other documents

| File | Topic |
|---|---|
| [architecture.md](architecture.md) | Deeper architecture notes |
| [CUSTOM_DOMAIN.md](CUSTOM_DOMAIN.md) | Domain + Cloudflare Tunnel setup |
| [PROJECT_LIFECYCLE.md](PROJECT_LIFECYCLE.md) | Suspend / resume / delete |
| [build-configuration.md](build-configuration.md) | How runtime detection works |
| [database.md](database.md) | Database details |
| [security.md](security.md) | Security model |
| [regions.md](regions.md) | Regions and workers |
