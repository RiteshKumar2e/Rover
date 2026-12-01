"""Public Git sources (no GitHub App needed): URL validation and branch listing."""
from __future__ import annotations

import subprocess

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import current_user
from app.api.routes import services as services_routes
from app.core.config import get_settings
from app.models import User
from rover_engine.security.urls import UnsafeURLError, validate_git_url

router = APIRouter(prefix="/api/git", tags=["git"])


@router.get("/inspect")
def inspect(url: str = Query(max_length=500), user: User = Depends(current_user)):
    try:
        clone_url, full_name = validate_git_url(url, get_settings().allowed_git_host_list,
                                                resolve=services_routes.RESOLVE_GIT_HOSTS)
    except UnsafeURLError as exc:
        raise HTTPException(422, str(exc)) from exc
    # `git ls-remote` only talks the git protocol to the validated public host; it fetches refs,
    # never repository code, and never executes anything from the repository.
    try:
        proc = subprocess.run(
            ["git", "-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "ls-remote", "--heads",
             "--symref", "--", clone_url, "HEAD", "refs/heads/*"],
            capture_output=True, text=True, timeout=20,
            env={"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "echo", "PATH": __import__("os").environ.get("PATH", "")})
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        raise HTTPException(502, "Could not reach the repository") from exc
    if proc.returncode != 0:
        raise HTTPException(422, "Repository not found or not public")
    branches, default = [], None
    for line in proc.stdout.splitlines():
        if line.startswith("ref: refs/heads/"):
            default = line.split()[1].removeprefix("refs/heads/")
        elif "\trefs/heads/" in line:
            sha, ref = line.split("\t", 1)
            branches.append({"name": ref.removeprefix("refs/heads/"), "sha": sha})
    return {"clone_url": clone_url, "repo_full_name": full_name, "default_branch": default,
            "branches": sorted(branches, key=lambda b: (b["name"] != default, b["name"]))}
