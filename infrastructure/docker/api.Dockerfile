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
# Migrations run inside the app at start-up, only when the database is behind (ROVER_MIGRATE_ON_START):
# one process and one database connection instead of a separate `alembic upgrade head` on every start.
ENV ROVER_MIGRATE_ON_START=1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
