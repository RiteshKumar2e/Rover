# Custom domain: riteshkr.xyz through a Cloudflare Tunnel

Rover's public edge for `riteshkr.xyz`. It uses a named Cloudflare Tunnel in front of the existing stack. No ports are opened on your PC, and TLS is handled by Cloudflare.

| Hostname | Goes to | What it serves |
|---|---|---|
| `rover.riteshkr.xyz` | `http://frontend:8080` | The Rover site and dashboard (nginx: production build + same-origin `/api`) |
| `app.riteshkr.xyz` | `http://frontend:8080` | Same app, until a separate dashboard service exists |
| `api.riteshkr.xyz` | `http://api:8000` | FastAPI directly (`/api/docs`, programmatic clients) |
| `*.riteshkr.xyz` | `http://traefik:80` | Deployed services as `<service>.riteshkr.xyz`, matched by exact host |

## How it is wired

- **`compose.edge.yml`** is an additive overlay. `docker-compose.yml` is unchanged and still runs locally on its own.
  - It adds `edge-tunnel`, a cloudflared connector started from a token. It joins `rover-internal` (frontend, api) and `rover-edge` (traefik) and publishes no host ports.
  - It overrides the api and worker containers with the public settings: `APP_URL`, `CORS_ORIGINS`, secure cookies, HTTPS enforcement, `DEPLOYMENT_BASE_DOMAIN=riteshkr.xyz`, `EDGE_TLS_TERMINATED=true`, `TRUST_CLOUDFLARE_HEADERS=true` and `SERVICE_TUNNELS=false`.
  - Your `backend/.env` keeps its localhost values, so `npm run dev` and the uvicorn you run on the host still work.
- **The frontend container** already serves the production build (multi-stage Dockerfile, nginx, SPA fallback). Port 5173 is only `npm run dev` and is not part of the public setup.
- **Traefik** behind the tunnel serves customer routes on plain HTTP (`EDGE_TLS_TERMINATED`), because cloudflared already carries the visitor's HTTPS. Without this, Traefik's https redirect would loop.
- **Unknown hosts** get Traefik's 404. A hostname is routed only when the worker wrote a route for a live, healthy container.
- **Reserved subdomains.** Service slugs can never be `rover`, `app`, `api`, `www`, `admin`, `status`, `docs` and similar names (`RESERVED_SLUGS`). Custom domains under `riteshkr.xyz` are refused; platform subdomains are assigned automatically.
- **Existing services** are re-routed to `<slug>.riteshkr.xyz` when the worker starts (`sync_all_routes`). They don't need a redeploy.
- **Client IPs.** nginx forwards the visitor's `X-Forwarded-Proto` and `CF-Connecting-IP`, and the API uses `CF-Connecting-IP` for rate limits only when `TRUST_CLOUDFLARE_HEADERS` is set.

## One-time Cloudflare setup

The zone is active on Cloudflare (nameservers `alla.ns.cloudflare.com` and `walt.ns.cloudflare.com`).

### 1. Remove the parking records

These were imported from the registrar's parking page (`parking1/2.gen.xyz`). Go to **DNS → Records** and delete all three:

| Type | Name | Content |
|---|---|---|
| A | `riteshkr.xyz` | `54.67.87.110` |
| A | `www` | `54.67.87.110` |
| A | `*` | `54.67.87.110` |

The wildcard matters most: until it is gone, every `<service>.riteshkr.xyz` goes to the parking server.

### 2. Create the tunnel

1. Open **Zero Trust** (left sidebar) and go to **Networks → Tunnels → Create a tunnel**.
2. Choose **Cloudflared** and name it `rover`.
3. On the install screen, pick **Docker** and copy only the token: the long string after `--token`. Don't run the command it shows; the compose overlay runs cloudflared.

### 3. Store the token (never commit it)

Add one line to `backend/.env`. That file is git-ignored:

```
CLOUDFLARE_TUNNEL_TOKEN=<paste token>
```

### 4. Add Public Hostnames to the tunnel

Open the tunnel, go to the **Public Hostname** tab and add these entries in this order (specific names first, wildcard last):

| Subdomain | Domain | Type | URL |
|---|---|---|---|
| `rover` | riteshkr.xyz | HTTP | `frontend:8080` |
| `app` | riteshkr.xyz | HTTP | `frontend:8080` |
| `api` | riteshkr.xyz | HTTP | `api:8000` |
| `*` | riteshkr.xyz | HTTP | `traefik:80` |

Cloudflare creates the matching proxied `CNAME → <tunnel-id>.cfargotunnel.com` records. If it says a record already exists, you missed one in step 1.

Optionally, point the apex `riteshkr.xyz` and `www` at `frontend:8080` as well, or add a redirect rule to `rover.riteshkr.xyz`.

**SSL/TLS → Overview** can stay on its default. Universal SSL covers `riteshkr.xyz` and one level of subdomains (`*.riteshkr.xyz`), which is exactly the `<service>.riteshkr.xyz` shape. Deeper names such as `a.b.riteshkr.xyz` would need Advanced Certificate Manager (paid).

### 5. Update external integrations

- **GitHub OAuth app:** set the callback to `https://rover.riteshkr.xyz/api/auth/oauth/github/callback`.
- **GitHub App:** setup URL `https://rover.riteshkr.xyz/api/github/setup`, webhook `https://rover.riteshkr.xyz/api/github/webhook`.
- **Google OAuth:** authorised redirect URI `https://rover.riteshkr.xyz/api/auth/oauth/google/callback`.
- **Turnstile:** add `rover.riteshkr.xyz` and `app.riteshkr.xyz` to the site key's hostnames.

## Commands (PowerShell, from `D:\Desktop\Rover`)

```powershell
# Validate the merged configuration (prints nothing on success)
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml config --quiet

# Start, or apply changes. Rebuilds the frontend with the public site URL and recreates api/worker with the edge settings.
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml up -d --build

# Status and tunnel health
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml ps
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml logs -f edge-tunnel

# Stop only the public tunnel (the site goes offline; everything else keeps running)
docker compose --env-file backend/.env -f docker-compose.yml -f compose.edge.yml stop edge-tunnel

# Back to local-only (localhost settings from backend/.env)
docker compose --env-file backend/.env up -d
```

Don't run the old Quick Tunnel (`--profile tunnel`, `scripts\start-tunnel.ps1`) at the same time. The named tunnel replaces it.

## Tests after activation

```powershell
curl.exe -sI https://rover.riteshkr.xyz                    # 200, served by nginx through Cloudflare
curl.exe -s  https://rover.riteshkr.xyz/api/health         # {"status":"ok"...}
curl.exe -s  https://api.riteshkr.xyz/api/health           # same API, direct hostname
curl.exe -sI -H "Origin: https://evil.example" https://api.riteshkr.xyz/api/plans    # no Access-Control-Allow-Origin
curl.exe -sI -H "Origin: https://app.riteshkr.xyz" https://api.riteshkr.xyz/api/plans # Access-Control-Allow-Origin: https://app.riteshkr.xyz
curl.exe -sI https://no-such-service.riteshkr.xyz          # 404 from Traefik, not some other container
docker restart rover-edge-tunnel-1; Start-Sleep 20; curl.exe -sI https://rover.riteshkr.xyz   # recovers on its own
```

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `edge-tunnel` exits with "Set CLOUDFLARE_TUNNEL_TOKEN" | The token is missing from `backend/.env`, or `--env-file backend/.env` was left off the command. |
| Cloudflare error 1033 | The tunnel isn't connected. Check the `edge-tunnel` logs and that the container is running. |
| Cloudflare error 502 or 503 on a hostname | The URL in Public Hostnames is wrong. Use the service names `frontend:8080`, `api:8000`, `traefik:80`, not `localhost`. |
| `<service>.riteshkr.xyz` shows the parking page | The old `*` A record still exists. Delete it. |
| `<service>.riteshkr.xyz` returns 404 | The service isn't live, or the worker hasn't re-synced routes yet. Restart the worker or redeploy. |
| Redirect loop on a service | Traefik is terminating TLS itself. `EDGE_TLS_TERMINATED` must be `true` for the worker. |
| Sign-in works locally but not on the domain | Update the OAuth callback URLs (step 5). Cookies are `Secure` on the domain, so use https. |

## Security limitations

- This PC is the only server. When it sleeps or reboots, every hostname is offline until Docker starts again (all containers use `restart: unless-stopped`).
- Customer code runs on the same Docker host as the platform. Isolation is per-service networks and hardened containers, not separate machines. Keep `TRUSTED_REPOS` limited to code you trust.
- The tunnel token gives whoever holds it the ability to serve traffic for these hostnames. Keep it only in `backend/.env`. If it leaks, rotate it in Zero Trust → Tunnels.
- The Docker socket is mounted only into the worker and is never reachable through any hostname.
- Cloudflare's free plan applies: no uptime SLA, Universal SSL for one subdomain level, and request limits apply.
