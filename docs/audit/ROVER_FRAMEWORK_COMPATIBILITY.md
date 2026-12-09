# Rover framework compatibility (2026-12-09)

**Labels.**
- **AVAILABLE**: supported, with evidence.
- **PARTIAL**: works with limits.
- **UNSUPPORTED**: Rover cannot run it.

**Evidence levels.**
- **Live**: a real service on the production host, answering over HTTPS.
- **Unit**: detection and Dockerfile generation, tested in `deployment-engine/tests` (98 tests, PASS).
- **Smoke**: `deployment-engine/scripts/smoke_runtimes.py` builds and runs sample apps on real Docker. It was **not re-run in this
  audit**: NOT TESTED today.

| Framework / tool | Status | Evidence | Notes |
|---|---|---|---|
| Node.js: npm, pnpm, yarn, bun | AVAILABLE | Live (4 Node services), Unit | Lockfile picks the package manager; Node version from `engines` / `.nvmrc` |
| Express, Fastify, NestJS | AVAILABLE | Unit | Must listen on `0.0.0.0:$PORT` |
| Next.js (SSR, `next start`) | AVAILABLE | Live (`rover-nextjs-demo`), Unit | No forced static export. ISR, middleware and image optimisation run in `next start` but were not each tested individually: NOT TESTED |
| React, Vite, Vue, Svelte, Angular, Astro (SPA) | AVAILABLE | Live (`portfolio`), Unit | Rover's `spa-server.mjs`: SPA fallback, MIME types, long cache for hashed assets, gzip |
| Django (gunicorn, WSGI) | AVAILABLE | Live (`isekai-tracker`), Unit | `migrate` on start; `collectstatic` when `STATIC_ROOT` is set; Node added for bundled front-ends; missing `SECRET_KEY` is generated. SQLite on the read-only filesystem fails if migrations are pending: PARTIAL for SQLite |
| FastAPI (uvicorn), Flask (gunicorn) | AVAILABLE | Unit | requirements.txt, pyproject (uv/poetry), Pipfile |
| Commands from railway.toml, railway.json, render.yaml, Procfile | AVAILABLE | Unit (`test_commands_declared_for_railway_render_or_heroku_are_suggested`) | Used when present |
| Go | AVAILABLE | Unit; earlier real builds per the README | Smoke: NOT TESTED today |
| Rust (Cargo) | AVAILABLE | Unit; earlier real builds per the README | Smoke: NOT TESTED today |
| Java (Maven, Gradle, Spring Boot) | AVAILABLE | Unit; earlier real builds per the README | Smoke: NOT TESTED today |
| Custom Dockerfile | AVAILABLE | Unit | Built by BuildKit with the same hardening at run time |
| Ruby, PHP, others | UNSUPPORTED without a Dockerfile | Detection only | Supported through a custom Dockerfile |
| Static hosting (CDN) | UNSUPPORTED | n/a | Every service is a server process |
| Background workers and cron jobs as service types | UNSUPPORTED (PLANNED) | n/a | Only web services exist |
| Managed PostgreSQL | UNSUPPORTED (PLANNED) | n/a | Bring your own `DATABASE_URL` |

**Detection rule.** The runtime comes from manifest files such as `package.json`, `requirements.txt`,
`manage.py`, `go.mod`, `Cargo.toml`, `pom.xml` and `Dockerfile`, and from build configuration. It is never
chosen from an incidental dependency.

**To refresh this matrix with real builds:**

```
cd deployment-engine
python scripts/smoke_runtimes.py
```

`FWVERIFY_BUILDER=rover-builder` builds on the production builder.
