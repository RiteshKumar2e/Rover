"""Repository checkout for the build plane."""
from __future__ import annotations

import os
import re

from rover_engine.orchestration.runner import LineSink, Runner

_REF_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,255}$")
_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "HOME", "TEMP", "TMP")}
    # Never prompt; never follow local config that could run helpers.
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_ASKPASS": "echo"})
    return env


def checkout(runner: Runner, clone_url: str, branch: str, dest: str, *, commit_sha: str | None,
             on_line: LineSink, token: str | None = None, should_cancel=None) -> str:
    """Shallow-clone ``branch`` into ``dest``; optionally pin ``commit_sha``. Returns HEAD sha.

    ``clone_url`` must already be validated (see security.urls). A GitHub installation token
    is passed via an http.extraHeader for this single command and is never written to disk.
    """
    if not _REF_RE.match(branch) or branch.startswith("-") or ".." in branch:
        raise ValueError("Invalid branch name")
    if commit_sha and not _SHA_RE.match(commit_sha):
        raise ValueError("Invalid commit SHA")
    base = ["git", "-c", "protocol.file.allow=never", "-c", "core.hooksPath=/dev/null"]
    if token:
        import base64
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        base += ["-c", f"http.extraHeader=Authorization: Basic {basic}"]
    depth = "50" if commit_sha else "1"
    res = runner.run(base + ["clone", "--depth", depth, "--branch", branch, "--single-branch", "--no-tags",
                             "--", clone_url, dest], on_line=on_line, timeout=300, should_cancel=should_cancel,
                     env=_git_env())
    if res.returncode != 0:
        raise RuntimeError("git clone failed")
    if commit_sha:
        res = runner.run(["git", "-C", dest, "checkout", "--detach", commit_sha], on_line=on_line, timeout=60,
                         env=_git_env())
        if res.returncode != 0:
            raise RuntimeError(f"Commit {commit_sha} not found in the last 50 commits of {branch}")
    head = runner.run(["git", "-C", dest, "rev-parse", "HEAD"], timeout=30, env=_git_env(), capture=True)
    return head.output.strip().splitlines()[-1] if head.output.strip() else (commit_sha or "")


def head_commit_message(runner: Runner, dest: str) -> str:
    res = runner.run(["git", "-C", dest, "log", "-1", "--format=%s"], timeout=30, env=_git_env(), capture=True)
    return res.output.strip()[:500]
