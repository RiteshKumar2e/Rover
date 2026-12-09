# Rover overview
Rover is a developer platform that builds and runs web services from Git. Every service is a long-running server process that listens on `0.0.0.0:$PORT`; Rover has no static/CDN hosting. Flow: connect a GitHub repository (or paste a public Git URL) → Rover inspects it and proposes root folder, runtime, package manager, build and start commands with evidence → add environment variables → Create and deploy. Each service gets `https://<service>.riteshkr.xyz` on this installation. Rover runs on a single machine today (no high availability, no SLA).

# Supported frameworks and runtimes
Node.js (npm, pnpm, yarn, bun; Express, Fastify, NestJS), Next.js (always `next start` or your `npm start`; server rendering supported, `output: 'export'` not required), React/Vite/Vue/Svelte/Angular/Astro single-page apps (served by Rover's own production server `node .rover/spa-server.mjs dist` with SPA fallback, correct MIME types, long caching for hashed assets, gzip), Python (pip, uv, poetry, pipenv; FastAPI, Flask and Django auto-detected), Go, Rust (Cargo), Java (Maven, Gradle), and any app with its own Dockerfile. Ruby, PHP and other runtimes are detected but need a Dockerfile. Not available (planned): managed PostgreSQL, background worker and cron job service types, static hosting, paid plans.

# Django
Pick Django or Auto-detect. Default start: `python manage.py migrate --noinput && gunicorn <project>.wsgi:application --bind 0.0.0.0:$PORT`. Rover builds a bundled JS front-end first (package.json with a build script in frontend/, client/, web/, ui/, static_src/, assets/ or root), runs `collectstatic` when STATIC_ROOT is set, and warns when ALLOWED_HOSTS or CSRF_TRUSTED_ORIGINS miss the service address or the database is SQLite. No config file is needed; commands in railway.toml, railway.json, render.yaml or Procfile are used if present (Node.js is added to the Python image when they run npm/pnpm/yarn). If settings require a signing key such as SECRET_KEY or DJANGO_SECRET_KEY and it is unset, Rover generates one, saves it as a secret under Environment and finishes the deploy with a warning; third-party keys (e.g. STRIPE_SECRET_KEY) are never invented and a missing one stops the deploy naming the variable. Allow the service address with `ALLOWED_HOSTS = [os.getenv("ROVER_EXTERNAL_HOSTNAME", "localhost")]` and `CSRF_TRUSTED_ORIGINS = [os.getenv("ROVER_EXTERNAL_URL", "http://localhost")]`. A Django deploy that answers 400 Bad Request on the public host is refused before traffic switches. SQLite on the read-only filesystem fails if migrations are pending: use PostgreSQL via DATABASE_URL.

# Deployment lifecycle and health checks
Statuses: queued → preparing → building → deploying → live, or failed / cancelled / superseded. Steps: clone (GitHub tokens are short-lived and scoped to the repository), detect, generate Dockerfile (or use yours), BuildKit build (environment passed as a BuildKit secret, never in image layers), start a hardened container, HTTP health check on the health-check path (default `/`) and port, then switch traffic. A failed build, crash or failed health check never replaces the running version: the previous release keeps serving. A newer deploy queued while another is queued supersedes it; an older deploy that finishes after a newer one went live does not take traffic back. Redeploy, roll back (reuses the old image while it is kept; the newest few images per service are kept) or cancel from the Deploys tab. An unchanged commit and changes to runtime-only variables reuse the built image (no build). Build-time variables (VITE_*, NEXT_PUBLIC_*, REACT_APP_*, names used in build commands) force a rebuild. Builds time out (BUILD_TIMEOUT_SECONDS, default 1800 s) and may wait for a free build slot.

# Build configuration
Override root directory, runtime, build command, start command, port, Dockerfile path and health-check path in service Settings; your overrides are kept across detection. Build and start commands must be single-line. The app must bind `0.0.0.0:$PORT`; frontend dev-server ports (e.g. Vite 5173) are never used. Every service receives ROVER_EXTERNAL_HOSTNAME and ROVER_EXTERNAL_URL.

# GitHub integration
Connect GitHub from Integrations (Rover GitHub App: contents read, metadata read, statuses write). Repositories you grant to the installation appear in the repository picker; to add one, open Integrations > Configure on GitHub, grant it, then Refresh. Auto-deploy builds the connected branch on push; a redelivered push of a commit already building or live is ignored. If the app is uninstalled or suspended, deploys pause until you reconnect. Error "Rover's GitHub connection has no access to owner/repo": grant the repository to the installation.

# Environment variables
Add in the service Environment tab, paste a .env with Import .env, or Bulk edit. Values are encrypted at rest and write-only: never shown again after saving; enter a new value to replace one. Values are masked in logs. Changing a runtime-only variable redeploys the existing image quickly; build-time variables trigger a rebuild.

# Custom domains
Add a domain in the service Domains tab. Ownership is verified with a DNS TXT record at `_rover-challenge.<your-domain>` containing the token shown; point the domain with a CNAME to the target shown on the page. A domain is not marked verified just because it resolves. TLS for *.riteshkr.xyz ends at Cloudflare on this installation.

# Logs and metrics
Logs tab: Build, Deploy and Runtime streams with search, level and time filters, pause/resume, copy and download; Rover's own steps start with "==>". Events tab: every deploy step and setting change with who made it. Metrics tab: CPU, memory, network, restarts and health sampled from the container every 30 seconds.

# Service management
Actions: Restart, Stop, Start (when stopped), Deploy (latest commit). Project Settings > Danger zone: Suspend (stops running services, deletes nothing; deploys and service actions are refused while suspended), Resume (restarts only services that were running; each must pass its health check), Delete (permanent, type the exact project name).

# Plans and usage limits
Free plan defaults: 750 MB memory and 1 vCPU per service, 500 build minutes, 2000 instance hours and 10 GB bandwidth per month, 25 services, 3 custom domains. Pro (2.5 GB, 2 vCPU) is not available yet and there is no payment processing. An administrator can change limits, so always read the user's actual numbers with get_usage_summary. When monthly build minutes, instance hours or bandwidth are used up, new deploys are blocked until the period resets; running services keep serving.

# Security model
Containers run as non-root with all capabilities dropped, no-new-privileges, read-only root filesystem with a small tmpfs, memory/CPU/PID limits, and a dedicated network per service. Customer apps can reach the internet but not the host, private networks, cloud metadata, Rover's control plane or other customers. Containers share the host kernel (runc); this is not VM-level isolation.

# Common errors and fixes
- `next: not found` / `vite: not found` / `nest: not found`: the CLI is a devDependency that was not installed, or the build ran in the wrong folder. Check the root directory, keep the lockfile committed, and make sure the build command runs where package.json is.
- `npm ERR! code ERESOLVE`: peer dependency conflict; fix versions or add an .npmrc with `legacy-peer-deps=true`.
- Missing package.json / "Root directory not found": set the service root directory to the folder that contains package.json (monorepos).
- `Cannot find module` / `ERR_MODULE_NOT_FOUND`: wrong start path, missing build step, or ESM/CommonJS mismatch ("type": "module" vs require).
- `EADDRINUSE` or health check failing: the app must listen on `process.env.PORT` / `$PORT` on 0.0.0.0, and answer the health-check path.
- `uvicorn: not found` / `gunicorn: not found`: add it to requirements.txt (or pyproject).
- FastAPI start: `uvicorn main:app --host 0.0.0.0 --port $PORT` where `main` is the module and `app` the FastAPI object.
- Django `ImproperlyConfigured: SECRET_KEY`: set SECRET_KEY under Environment (Rover generates one automatically for signing keys).
- Django 400 Bad Request / DisallowedHost: add the host to ALLOWED_HOSTS (see Django).
- ERR_TOO_MANY_REDIRECTS: the app forces HTTPS; trust the proxy header, e.g. Django `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`.
- "Container exited (code N) during startup: XError: ...": the app crashed on start; the named error is the app's last error line in the runtime/deploy log.
- Exit code 137 / OOMKilled: out of memory for the plan's limit; reduce memory use.
- Permission denied writing files: the root filesystem is read-only; write only to /tmp or use external storage.
- "Could not determine the runtime": choose a runtime in Settings and redeploy.
- Next.js server app configured as a static site: use the Node/Next.js runtime with `next start`.
