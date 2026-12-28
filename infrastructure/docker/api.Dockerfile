# Rover control-plane API. Never runs customer code; has no Docker socket.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/srv/backend:/srv/deployment-engine
# git is only used for `git ls-remote` against validated public hosts (branch listing).
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/* \
 && useradd -u 10002 -m rover
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install -r requirements.txt
COPY backend/ /srv/backend/
COPY deployment-engine/ /srv/deployment-engine/
# Precompile once at build time: the container is read-only, so without this Python recompiles
# every module on every start (seconds of start-up time).
RUN python -m compileall -q /srv/backend/app /srv/backend/migrations /srv/deployment-engine
USER rover
EXPOSE 8000
# Migrations run once at start-up, only when the database is behind (ROVER_MIGRATE_ON_START), in
# app.prestart, BEFORE the worker processes start, so several processes never migrate at once.
#
# API_WORKERS processes so request handling (JSON, Pydantic, middleware) can use both CPUs of the
# container's 2-CPU ceiling; database waits no longer block a process (app/core/hrana_http.py releases the
# GIL). 3, not 4: four processes importing the app at once on 2 CPUs missed uvicorn's 5 s start-up ping
# (one was killed and restarted, 2026-12-04). Each process adds ~95 MB.
# --timeout-worker-healthcheck: uvicorn's supervisor killed a worker that took > 5 s to answer its first ping
# while the others were importing and connecting to Turso, and the restart cost ~45 s of api downtime
# (2026-12-07). 30 s rides out a slow start; a genuinely hung worker is still replaced.
ENV ROVER_MIGRATE_ON_START=1 API_WORKERS=3
# --forwarded-allow-ips: Docker's private address pools, never '*'. With '*' uvicorn takes the leftmost
# X-Forwarded-For entry, which the visitor can forge; with ranges it takes the last untrusted hop.
CMD ["sh", "-c", "python -m app.prestart && ROVER_STARTUP_DONE=1 exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers \"$API_WORKERS\" --timeout-worker-healthcheck 30 --proxy-headers --forwarded-allow-ips='172.16.0.0/12,192.168.0.0/16'"]
