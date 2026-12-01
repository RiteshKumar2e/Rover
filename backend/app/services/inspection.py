"""Repository inspection for build configuration suggestions.

Results are cached per (repository, commit): a commit never changes, so a cached snapshot is
always correct for it. Only file names and a bounded set of small manifest files are stored.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import RepoInspection
from app.services import github as gh
from rover_engine.runtimes.detect import DictRepo, detect_for_runtime
from rover_engine.runtimes.inspect import SubRepo, _ignored, inspect

CACHE_VERSION = 1
MAX_PATHS = 4000

# Swappable in tests.
HEAD_SHA = gh.head_sha
SNAPSHOT = gh.repo_snapshot


def _trim_paths(paths: list[str]) -> list[str]:
    keep = [p for p in paths if not _ignored(p.rsplit("/", 1)[0] if "/" in p else "")]
    return keep[:MAX_PATHS]


def snapshot(db: Session, installation_id: int, repo: str, branch: str, sha: str | None = None) -> dict:
    sha = sha or HEAD_SHA(installation_id, repo, branch)
    row = db.scalar(select(RepoInspection).where(RepoInspection.repo_full_name == repo, RepoInspection.commit_sha == sha))
    if row is not None and row.result.get("v") == CACHE_VERSION:
        return {**row.result, "cached": True}
    snap = SNAPSHOT(installation_id, repo, sha)
    data = {"v": CACHE_VERSION, "commit_sha": sha, "paths": _trim_paths(snap["paths"]), "files": snap["files"],
            "truncated": snap.get("truncated", False)}
    if row is None:
        db.add(RepoInspection(repo_full_name=repo, commit_sha=sha, result=data))
    else:
        row.result = data
    try:
        db.commit()
    except IntegrityError:  # a concurrent request cached the same commit
        db.rollback()
    return {**data, "cached": False}


def view(snap: dict) -> DictRepo:
    return DictRepo(snap["files"], snap["paths"])


def inspect_snapshot(snap: dict, root: str | None = None, runtime: str | None = None) -> dict:
    """Full inspection, plus a suggestion for an explicit root and/or runtime when given."""
    repo = view(snap)
    result = inspect(repo).to_dict()
    result.update(commit_sha=snap["commit_sha"], cached=snap.get("cached", False), truncated=snap.get("truncated", False))
    if root is not None or runtime:
        root = (root or "").strip("/")
        sub = SubRepo(repo, root) if root else repo
        root_exists = not root or any(p.startswith(root + "/") for p in snap["paths"])
        if not root_exists:
            result["selected"] = {"root": root, "error": f"Folder '{root}' does not exist in this commit", "detection": None}
        elif runtime and runtime != "auto":
            det = detect_for_runtime(sub, runtime)
            result["selected"] = {"root": root, "detection": det.to_dict() if det else None,
                                  "error": None if det else f"No {runtime} project files found in '{root or '/'}'"}
        else:
            match = next((c for c in result["candidates"] if c["root"] == root), None)
            result["selected"] = {"root": root, "detection": match["detection"] if match else None,
                                  "error": None if match else f"No application recognised in '{root or '/'}'"}
    return result


def refresh_suggestions(service_ids: list[str], installation_id: int, repo: str, sha: str) -> None:
    """After a push to a service that does not auto-deploy: store the new suggestion only.
    Saved configuration fields are never changed here; the user applies suggestions explicitly."""
    from app.core.db import SessionLocal
    from app.models import ServiceConfiguration
    from app.models.base import utcnow

    with SessionLocal() as db:
        try:
            snap = snapshot(db, installation_id, repo, "", sha)
        except gh.GitHubError:
            return
        for cfg in db.scalars(select(ServiceConfiguration).where(ServiceConfiguration.service_id.in_(service_ids))):
            selected = inspect_snapshot(snap, cfg.root_directory, cfg.runtime).get("selected") or {}
            cfg.detection = selected.get("detection")
            cfg.detected_commit_sha, cfg.detected_at = sha, utcnow()
        db.commit()
