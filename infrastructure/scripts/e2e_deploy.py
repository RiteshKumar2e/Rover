"""End-to-end deployment check using the e2e container stack (infrastructure/compose/e2e.override.yml),
which uses Rover's real Turso database. Test records (user e2e@example.com, its workspace and service) are
deleted again when the script exits, whether it passed or failed.

Registers a user, deploys a small trusted public repository through the real API, waits for the real
worker to build and run it, then requests the service through its public Cloudflare Quick Tunnel URL.
Also exercises stop, start and restart. Prints what actually happened; exits non-zero on any failure.

    python infrastructure/scripts/e2e_deploy.py [--base http://127.0.0.1:8090] [--repo URL]
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import secrets
import atexit
import subprocess
import sys
import time

import httpx

p = argparse.ArgumentParser()
p.add_argument("--base", default="http://127.0.0.1:8090")
p.add_argument("--repo", default="https://github.com/render-examples/express-hello-world")
p.add_argument("--api-container", default="rover-e2e-api-1")
p.add_argument("--build-command", default="", help="Saved build command (e.g. 'npm run build'); empty = detected")
p.add_argument("--expect", default="", help="Text the deployed page must contain")
p.add_argument("--keep", action="store_true",
               help="Leave the deployed service running and print its URL (clean up later with --cleanup-only)")
p.add_argument("--cleanup-only", action="store_true", help="Only delete the e2e test records, then exit")
args = p.parse_args()
if ":8000" in args.base or ":5173" in args.base:
    sys.exit("Refusing to run through the developer servers; use the e2e stack on :8090")

c = httpx.Client(base_url=args.base, headers={"X-Rover-Client": "web"}, timeout=30)
started = time.time()
created: dict = {}
PASSWORD = 'Rv-' + secrets.token_urlsafe(18)  # throwaway test user, random per run


def cleanup() -> None:
    """Remove everything this run created in Turso and Docker."""
    if created.get("service"):
        try:
            c.delete(f"/api/services/{created['service']}")
            time.sleep(15)  # worker removes the container, tunnel and network
        except httpx.HTTPError:
            pass
    script = """
from sqlalchemy import delete, func, select
from app.core.db import SessionLocal
from app.models import User, Organization, OrganizationMember
with SessionLocal() as db:
    u = db.query(User).filter_by(email='e2e@example.com').one_or_none()
    if u:
        orgs = [m.organization_id for m in db.query(OrganizationMember).filter_by(user_id=u.id)]
        # Only workspaces whose sole member is the e2e user. SQL DELETE: the database cascades to members,
        # projects, services and deployments (the ORM would try to null organization_members instead).
        own = [o for o in orgs if db.scalar(select(func.count()).select_from(OrganizationMember)
                                            .where(OrganizationMember.organization_id == o)) == 1]
        if own:
            db.execute(delete(Organization).where(Organization.id.in_(own)))
        db.execute(delete(User).where(User.id == u.id))
        db.commit()
        print('removed e2e user and', len(own), 'workspace(s)')
    else:
        print('no e2e user to remove')
"""
    r = subprocess.run(["docker", "exec", args.api_container, "python", "-c", script], capture_output=True, text=True)
    print("cleanup:", (r.stdout or r.stderr).strip()[-300:])


atexit.register(cleanup)

# --keep leaves the service running; this file lets --cleanup-only log in again and delete it later.
STATE = os.path.join(tempfile.gettempdir(), "rover-e2e-state.json")
if args.cleanup_only:
    try:
        with open(STATE, encoding="utf-8") as fh:
            state = json.load(fh)
        c.post("/api/auth/login", json={"email": "e2e@example.com", "password": state["password"]})
        created["service"] = state.get("service")
    except (OSError, ValueError, KeyError):
        print("no saved e2e state; removing the test user and workspace only")
    sys.exit(0)  # atexit cleanup() deletes the service, then the user and workspace


def step(msg: str) -> None:
    print(f"[{time.time() - started:6.1f}s] {msg}", flush=True)


def must(resp: httpx.Response, *ok: int) -> dict:
    if resp.status_code not in (ok or (200, 201)):
        sys.exit(f"FAILED {resp.request.method} {resp.request.url.path}: {resp.status_code} {resp.text[:400]}")
    return resp.json() if resp.content else {}


def public_get(url: str, tries: int = 40) -> httpx.Response | None:
    for _ in range(tries):
        try:
            r = httpx.get(url, timeout=15, follow_redirects=True)
            if r.status_code == 200:
                return r
        except httpx.HTTPError:
            pass
        time.sleep(3)
    return None


step("register test user")
must(c.post("/api/auth/register", json={"email": "e2e@example.com", "password": PASSWORD, "name": "E2E"}), 201, 409)
subprocess.run(["docker", "exec", args.api_container, "python", "-c",
                "from app.core.db import SessionLocal; from app.models import User; from app.models.base import utcnow\n"
                "with SessionLocal() as db:\n u=db.query(User).filter_by(email='e2e@example.com').one(); u.email_verified_at=utcnow(); db.commit()"],
               check=True, capture_output=True)
must(c.post("/api/auth/login", json={"email": "e2e@example.com", "password": PASSWORD}))
me = must(c.get("/api/auth/me"))
org = me["organizations"][0]["id"]

regions = must(c.get("/api/regions?country=IN"))
step(f"regions: default={regions['default_region']}")
if not regions["default_region"]:
    sys.exit("FAILED no region has a worker online")

project = must(c.post(f"/api/orgs/{org}/projects", json={"name": "E2E"}), 201)
svc = must(c.post("/api/services", json={
    "project_id": project["id"], "name": f"e2e-hello-{int(time.time()) % 100000}", "region": regions["default_region"],
    "source": {"type": "public_git", "repo_url": args.repo, "branch": "main"}, "runtime": "auto", "deploy_now": True,
    **({"build_command": args.build_command} if args.build_command else {}),
    "env_vars": [{"key": "GREETING", "value": "from-rover-e2e", "is_secret": False}],
}), 201)
created["service"] = svc["id"]
dep = svc["deployment"]
step(f"service {svc['slug']} created; deployment {dep['id'][:8]} {dep['status']}")

last = None
while True:
    d = must(c.get(f"/api/deploys/{dep['id']}"))
    if d["status"] != last:
        step(f"deployment status: {d['status']}")
        last = d["status"]
    if d["status"] in ("live", "failed", "cancelled"):
        break
    if time.time() - started > 1500:
        sys.exit("FAILED deployment did not finish in 25 minutes")
    time.sleep(5)

build = must(c.get(f"/api/services/{svc['id']}/logs?stream=build&deployment_id={dep['id']}&limit=1000"))
deploy_log = must(c.get(f"/api/services/{svc['id']}/logs?stream=deploy&deployment_id={dep['id']}&limit=200"))
step(f"build log lines: {len(build)}; deploy log lines: {len(deploy_log)}")
for line in deploy_log[-8:]:
    print("        deploy |", line["message"][:160])
if d["status"] != "live":
    for line in build[-25:]:
        print("        build |", line["message"][:200])
    sys.exit(f"FAILED deployment ended {d['status']}: {d.get('error_message')}")

detail = must(c.get(f"/api/services/{svc['id']}"))
url = detail["url"]
step(f"service URL: {url} (temporary={detail.get('url_is_temporary')})")
if not detail.get("url_is_temporary"):
    sys.exit("FAILED no public tunnel URL was recorded for the service")
r = public_get(url)
if r is None:
    sys.exit(f"FAILED {url} did not answer 200 through Cloudflare")
step(f"PUBLIC OK: GET {url} -> {r.status_code}, {len(r.content)} bytes: {r.text[:80]!r}")
if args.expect and args.expect not in r.text:
    sys.exit(f"FAILED the page does not contain {args.expect!r}")

step("stop service")
must(c.post(f"/api/services/{svc['id']}/stop"), 202)
for _ in range(40):
    if must(c.get(f"/api/services/{svc['id']}"))["status"] == "stopped":
        break
    time.sleep(3)
s = must(c.get(f"/api/services/{svc['id']}"))
step(f"after stop: status={s['status']} url_is_temporary={s.get('url_is_temporary')}")
if s["status"] != "stopped":
    sys.exit("FAILED service did not stop")

step("start service")
must(c.post(f"/api/services/{svc['id']}/start"), 202)
for _ in range(60):
    s = must(c.get(f"/api/services/{svc['id']}"))
    if s["status"] == "live" and s.get("url_is_temporary"):
        break
    time.sleep(3)
step(f"after start: status={s['status']} url={s['url']}")
r = public_get(s["url"])
if r is None:
    sys.exit("FAILED service not reachable after start")
step(f"PUBLIC OK after start: {s['url']} -> {r.status_code}")

step("restart service")
must(c.post(f"/api/services/{svc['id']}/restart"), 202)
time.sleep(8)
r = public_get(s["url"], tries=20)
step(f"after restart: {'reachable' if r else 'NOT reachable'}")
activity = must(c.get(f"/api/services/{svc['id']}/activity"))
step(f"activity entries: {len(activity)}; latest: {[a['title'] for a in activity[:4]]}")
infra = must(c.get("/api/infrastructure"))
w = infra["workers"][0] if infra["workers"] else {}
step(f"infrastructure: db={infra['database']['ok']} queue={infra['queue']['ok']} docker={w.get('docker')} "
     f"service_containers={w.get('service_containers')} tunnels={w.get('tunnel_containers')}")
print("\nE2E RESULT: PASS" if r else "\nE2E RESULT: FAIL (restart)")
if args.keep and r:
    atexit.unregister(cleanup)
    fd = os.open(STATE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"password": PASSWORD, "service": svc["id"]}, fh)
    print(f"\nKEPT RUNNING: {s['url']}\n(temporary Cloudflare URL; remove with: "
          f"python infrastructure/scripts/e2e_deploy.py --cleanup-only)")
sys.exit(0 if r else 1)
