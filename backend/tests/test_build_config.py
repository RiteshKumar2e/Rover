"""Build configuration: repository inspection, overrides, suggestions and the worker using them."""
import json
import os
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Deployment, GitHubInstallation, RepoInspection, ServiceConfiguration
from app.services import inspection
from app.workers import pipeline
from tests.conftest import make_client, make_project, service_payload
from rover_engine.orchestration.runner import CommandResult
from tests.test_pipeline import FakeDocker

SHA = "1" * 40
MONOREPO = {
    "package.json": json.dumps({"name": "root", "workspaces": ["apps/*"], "scripts": {"build": "turbo build"}}),
    "pnpm-workspace.yaml": "packages:\n  - apps/*\n",
    "apps/web/package.json": json.dumps({"dependencies": {"vite": "5"}, "scripts": {"build": "vite build"}}),
    "apps/api/package.json": json.dumps({"dependencies": {"express": "4"}, "scripts": {"start": "node index.js"}}),
    "services/worker/go.mod": "module w\n\ngo 1.22\n",
    "services/worker/main.go": "package main",
}


@pytest.fixture
def github(user, monkeypatch):
    s = get_settings()
    for k, v in {"github_app_id": "1", "github_app_private_key": "k", "github_webhook_secret": "whsec"}.items():
        monkeypatch.setattr(s, k, v)
    calls = {"snapshot": 0}
    repo = {"files": dict(MONOREPO)}

    def snapshot(installation_id, full_name, sha):
        calls["snapshot"] += 1
        return {"paths": list(repo["files"]), "files": dict(repo["files"]), "truncated": False}

    from app.services import repo_access

    # The installation below stands in for a real one; GitHub's access check is covered in test_github_access.
    monkeypatch.setattr(repo_access, "VERIFY", lambda inst, name: {"full_name": name, "private": False})
    monkeypatch.setattr(inspection, "HEAD_SHA", lambda *a: SHA)
    monkeypatch.setattr(inspection, "SNAPSHOT", snapshot)
    with SessionLocal() as db:
        inst = GitHubInstallation(organization_id=user["org_id"], installation_id=42, account_login="acme")
        db.add(inst)
        db.commit()
        return {"inst_id": inst.id, "calls": calls, "repo": repo}


def _inspect(user, github, **params):
    q = {"repo": "acme/mono", "branch": "main", **params}
    return user["client"].get(f"/api/github/installations/{github['inst_id']}/inspect", params=q)


def test_inspect_suggests_roots_with_evidence_and_caches(user, github):
    r = _inspect(user, github)
    assert r.status_code == 200, r.text
    data = r.json()
    roots = [c["root"] for c in data["candidates"]]
    assert data["monorepo"] and data["workspace_tool"] == "pnpm" and data["commit_sha"] == SHA
    assert data["recommended_root"] in {"apps/web", "apps/api"} and {"services/worker", ""} <= set(roots)
    web = next(c for c in data["candidates"] if c["root"] == "apps/web")["detection"]
    assert web["runtime"] == "node" and web["publish_directory"] == "dist" and web["package_manager"] == "pnpm"
    assert web["start_command"] == "node .rover/spa-server.mjs dist"  # served by Rover's Node.js server
    assert web["evidence"] and web["confidence"] in {"high", "medium", "low"}
    assert data["cached"] is False
    again = _inspect(user, github, root="services/worker").json()
    assert again["cached"] is True and github["calls"]["snapshot"] == 1  # commit is immutable: one fetch
    assert again["selected"]["detection"]["runtime"] == "go"
    with SessionLocal() as db:
        assert db.query(RepoInspection).filter_by(repo_full_name="acme/mono", commit_sha=SHA).count() == 1


def test_inspect_invalid_root_and_runtime_override(user, github):
    missing = _inspect(user, github, root="nope").json()["selected"]
    assert missing["detection"] is None and "does not exist" in missing["error"]
    wrong = _inspect(user, github, root="apps/api", runtime="go").json()["selected"]
    assert wrong["detection"] is None and "No go project files" in wrong["error"]
    forced = _inspect(user, github, root="apps/web", runtime="node").json()["selected"]
    assert forced["detection"]["publish_directory"] == "dist"
    assert _inspect(user, github, root="apps/web", runtime="static").status_code == 422  # no static hosting
    assert _inspect(user, github, root="../etc").status_code == 422
    assert _inspect(user, github, runtime="cobol").status_code == 422


def test_inspect_empty_repository(user, github):
    github["repo"]["files"] = {}
    data = _inspect(user, github).json()
    assert data["empty"] and data["candidates"] == [] and data["recommended_root"] is None


def test_inspect_requires_own_installation(user, github):
    from tests.conftest import register
    other = make_client()
    register(other, "eve@example.com")
    r = other.get(f"/api/github/installations/{github['inst_id']}/inspect", params={"repo": "acme/mono", "branch": "main"})
    assert r.status_code == 404


# ---- overrides --------------------------------------------------------------------------------------
def _service(user, **kw):
    p = make_project(user["client"], user["org_id"])
    r = user["client"].post("/api/services", json=service_payload(p["id"], deploy_now=False, **kw))
    assert r.status_code == 201, r.text
    return r.json()


def test_overrides_recorded_on_create_and_patch(user, jobs):
    explicit = _service(user, runtime="node", build_command="npm ci", start_command="node custom.js",
                        overridden_fields=["start_command"])
    assert explicit["config"]["overridden_fields"] == ["start_command"]
    legacy = _service(user, runtime="node", start_command="node a.js")  # no list: typed values count
    assert legacy["config"]["overridden_fields"] == ["runtime", "start_command"]
    c = user["client"]
    patched = c.patch(f"/api/services/{explicit['id']}", json={"build_command": "make"}).json()
    assert patched["config"]["overridden_fields"] == ["build_command", "start_command"]
    reset = c.patch(f"/api/services/{explicit['id']}", json={"overridden_fields": []}).json()
    assert reset["config"]["overridden_fields"] == []
    bad = c.post("/api/services", json=service_payload(explicit["project_id"], overridden_fields=["name"]))
    assert bad.status_code == 422


def test_apply_suggestion_needs_detection_then_clears_override(user, jobs):
    svc = _service(user, runtime="node", start_command="node custom.js", overridden_fields=["start_command"])
    c = user["client"]
    url = f"/api/services/{svc['id']}/config/apply-suggestion"
    assert c.post(url, json={"fields": ["start_command"]}).status_code == 409
    with SessionLocal() as db:
        cfg = db.query(ServiceConfiguration).filter_by(service_id=svc["id"]).one()
        cfg.detection = {"runtime": "node", "start_command": "npm start", "build_command": "npm ci", "supported": True}
        db.commit()
    out = c.post(url, json={"fields": ["start_command"]}).json()
    assert out["config"]["start_command"] == "npm start" and out["config"]["overridden_fields"] == []
    with SessionLocal() as db:
        cfg = db.query(ServiceConfiguration).filter_by(service_id=svc["id"]).one()
        cfg.detection = {"runtime": "python", "start_command": "python main.py", "supported": True}
        db.commit()
    mismatch = c.post(url, json={"fields": ["start_command"]})
    assert mismatch.status_code == 409 and "python" in mismatch.json()["detail"]


# ---- worker consumes saved config ----------------------------------------------------------------------
class RepoDocker(FakeDocker):
    def __init__(self, files: dict[str, str]):
        super().__init__()
        self.files = files
        self.dockerfiles: list[str] = []

    def run(self, args, *, on_line=None, capture=False, **kw):
        if args[0] == "git" and "clone" in args:
            dest = args[-1]
            for name, text in self.files.items():
                Path(dest, name).parent.mkdir(parents=True, exist_ok=True)
                Path(dest, name).write_text(text)
            return CommandResult(0)
        if args[:2] == ["docker", "build"]:
            path = args[args.index("-f") + 1] if "-f" in args else None
            if path and os.path.isfile(path):
                self.dockerfiles.append(Path(path).read_text())
        return super().run(args, on_line=on_line, capture=capture, **kw)


@pytest.fixture
def repo_docker(monkeypatch):
    def make(files):
        fake = RepoDocker(files)
        monkeypatch.setattr(pipeline, "RUNNER", fake)
        monkeypatch.setattr(pipeline, "http_health", lambda host, port, path: (True, "HTTP 200"))
        monkeypatch.setattr(get_settings(), "health_check_timeout_seconds", 3)
        return fake
    return make


def _deploy(user, **kw):
    p = make_project(user["client"], user["org_id"])
    svc = user["client"].post("/api/services", json=service_payload(p["id"], **kw)).json()
    return svc["id"], svc["deployment"]["id"]


PNPM_APP = {"package.json": json.dumps({"dependencies": {"express": "4"}, "scripts": {"start": "node server.js"}}),
            "pnpm-lock.yaml": ""}


def test_worker_follows_detection_but_keeps_overrides(user, jobs, repo_docker):
    fake = repo_docker(PNPM_APP)
    svc_id, dep_id = _deploy(user, runtime="node", build_command="npm ci", start_command="node custom.js",
                             overridden_fields=["runtime", "start_command"])
    assert pipeline.build_and_deploy(dep_id) == "live"
    with SessionLocal() as db:
        snap = db.get(Deployment, dep_id).config_snapshot
        cfg = db.query(ServiceConfiguration).filter_by(service_id=svc_id).one()
        assert snap["start_command"] == "node custom.js"  # override used exactly
        # "npm ci" was not an override and matched no previous suggestion -> kept as a legacy user value
        assert snap["build_command"] == "npm ci"
        assert cfg.detection["package_manager"] == "pnpm" and cfg.detected_commit_sha.startswith("c0ffee")
        assert cfg.start_command == "node custom.js"
    assert '"/bin/sh", "-c", "node custom.js"' in fake.dockerfiles[0]


def test_worker_refreshes_fields_it_suggested(user, jobs, repo_docker):
    repo_docker(PNPM_APP)
    svc_id, dep_id = _deploy(user, runtime="node", build_command="npm ci", start_command="npm start",
                             overridden_fields=[])
    with SessionLocal() as db:  # these values came from an earlier suggestion
        cfg = db.query(ServiceConfiguration).filter_by(service_id=svc_id).one()
        cfg.detection = {"runtime": "node", "build_command": "npm ci", "start_command": "npm start"}
        db.commit()
    dep_id = user["client"].post(f"/api/services/{svc_id}/deploys", json={}).json()["id"]
    assert pipeline.build_and_deploy(dep_id) == "live"
    with SessionLocal() as db:
        cfg = db.query(ServiceConfiguration).filter_by(service_id=svc_id).one()
        assert cfg.build_command == "pnpm install --frozen-lockfile" and cfg.start_command == "pnpm run start"
        assert db.get(Deployment, dep_id).config_snapshot["build_command"] == "pnpm install --frozen-lockfile"


def test_worker_builds_go_service(user, jobs, repo_docker):
    fake = repo_docker({"go.mod": "module x\n\ngo 1.22\n", "main.go": "package main"})
    _, dep_id = _deploy(user)
    assert pipeline.build_and_deploy(dep_id) == "live"
    with SessionLocal() as db:
        assert db.get(Deployment, dep_id).config_snapshot["runtime"] == "go"
    assert "FROM golang:1.22-bookworm AS build" in fake.dockerfiles[0]


def test_worker_rejects_unsupported_and_invalid_override(user, jobs, repo_docker):
    repo_docker({"Gemfile": "gem 'rails'"})
    _, dep_id = _deploy(user)
    assert pipeline.build_and_deploy(dep_id) == "failed"
    with SessionLocal() as db:
        assert "Dockerfile" in db.get(Deployment, dep_id).error_message
    repo_docker({"package.json": json.dumps({"scripts": {"start": "node s.js"}})})
    _, dep_id = _deploy(user, runtime="go", overridden_fields=["runtime"])  # no go.mod, no start command
    assert pipeline.build_and_deploy(dep_id) == "failed"
    with SessionLocal() as db:
        assert "start command" in db.get(Deployment, dep_id).error_message.lower()


# ---- push refresh for services that do not auto-deploy ----------------------------------------------------
def test_push_refreshes_suggestion_without_touching_config(user, jobs, github):
    import hashlib
    import hmac

    c = user["client"]
    p = make_project(c, user["org_id"])
    body = service_payload(p["id"], deploy_now=False, auto_deploy=False, runtime="node", root_directory="apps/api",
                           start_command="node custom.js", overridden_fields=["start_command"],
                           source={"type": "github_app", "installation_id": github["inst_id"],
                                   "repo_full_name": "acme/mono", "branch": "main"})
    svc = c.post("/api/services", json=body).json()
    push = json.dumps({"ref": "refs/heads/main", "after": SHA, "installation": {"id": 42},
                       "repository": {"full_name": "acme/mono"}, "head_commit": {"message": "x"}}).encode()
    sig = "sha256=" + hmac.new(b"whsec", push, hashlib.sha256).hexdigest()
    r = make_client().post("/api/github/webhook", content=push,
                           headers={"x-github-event": "push", "x-hub-signature-256": sig})
    assert r.status_code == 202 and r.json()["deployments"] == [] and jobs == []
    with SessionLocal() as db:
        cfg = db.query(ServiceConfiguration).filter_by(service_id=svc["id"]).one()
        assert cfg.detection["start_command"] == "npm start" and cfg.detected_commit_sha == SHA
        assert cfg.start_command == "node custom.js"  # never changed by a refresh
