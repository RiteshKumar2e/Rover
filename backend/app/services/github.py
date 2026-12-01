"""GitHub App client. Least-privilege permissions required by Rover:
  Repository: Contents (read), Metadata (read), Commit statuses (read & write)
  Events: Push, Installation, Installation repositories
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time

import httpx
import jwt

from app.core.config import get_settings


class GitHubNotConfigured(RuntimeError):
    pass


class GitHubError(RuntimeError):
    pass


def _private_key() -> str:
    key = get_settings().github_app_private_key
    # Allow base64-encoded or \n-escaped PEM in env files.
    if key and "BEGIN" not in key:
        try:
            key = base64.b64decode(key).decode()
        except Exception:
            pass
    return key.replace("\\n", "\n")


def app_jwt() -> str:
    s = get_settings()
    if not s.github_configured:
        raise GitHubNotConfigured("GitHub App credentials are not configured")
    now = int(time.time())
    return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": s.github_app_id}, _private_key(), algorithm="RS256")


def _client(token: str, kind: str = "Bearer") -> httpx.Client:
    return httpx.Client(base_url=get_settings().github_api_url, timeout=15, headers={
        "Authorization": f"{kind} {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "rover-platform"})


def _check(resp: httpx.Response) -> httpx.Response:
    if resp.status_code >= 400:
        raise GitHubError(f"GitHub API {resp.status_code}: {resp.json().get('message', '') if resp.content else ''}")
    return resp


def get_installation(installation_id: int) -> dict:
    with _client(app_jwt()) as c:
        return _check(c.get(f"/app/installations/{installation_id}")).json()


def installation_token(installation_id: int) -> str:
    """Short-lived (1h) token scoped to the installation. Never persisted."""
    with _client(app_jwt()) as c:
        return _check(c.post(f"/app/installations/{installation_id}/access_tokens")).json()["token"]


def list_repos(installation_id: int) -> list[dict]:
    with _client(installation_token(installation_id), "token") as c:
        data = _check(c.get("/installation/repositories", params={"per_page": 100})).json()
    return [{"full_name": r["full_name"], "private": r["private"], "default_branch": r["default_branch"],
             "updated_at": r.get("pushed_at")} for r in data.get("repositories", [])]


def list_branches(installation_id: int, full_name: str) -> list[str]:
    with _client(installation_token(installation_id), "token") as c:
        data = _check(c.get(f"/repos/{full_name}/branches", params={"per_page": 100})).json()
    return [b["name"] for b in data]


def list_commits(installation_id: int, full_name: str, branch: str) -> list[dict]:
    with _client(installation_token(installation_id), "token") as c:
        data = _check(c.get(f"/repos/{full_name}/commits", params={"sha": branch, "per_page": 20})).json()
    return [{"sha": x["sha"], "message": x["commit"]["message"].splitlines()[0][:200],
             "author": (x["commit"].get("author") or {}).get("name"), "date": (x["commit"].get("author") or {}).get("date")}
            for x in data]


def head_sha(installation_id: int, full_name: str, branch: str) -> str:
    with _client(installation_token(installation_id), "token") as c:
        return _check(c.get(f"/repos/{full_name}/commits/{branch}")).json()["sha"]


def repo_snapshot(installation_id: int, full_name: str, sha: str, max_files: int = 60,
                  max_bytes: int = 256_000) -> dict:
    """File listing and selected manifests at a commit, for build detection.
    Reads only: tree listing (one call) plus a bounded number of small files."""
    from concurrent.futures import ThreadPoolExecutor

    from rover_engine.runtimes.inspect import files_to_read

    token = installation_token(installation_id)
    with _client(token, "token") as c:
        tree = _check(c.get(f"/repos/{full_name}/git/trees/{sha}", params={"recursive": "1"})).json()
    blobs = {t["path"]: t.get("size", 0) for t in tree.get("tree", []) if t.get("type") == "blob"}
    wanted = [p for p in files_to_read(list(blobs)) if blobs.get(p, 0) <= 200_000][:max_files]

    def fetch(path: str) -> tuple[str, str | None]:
        with _client(token, "token") as c:
            r = c.get(f"/repos/{full_name}/contents/{path}", params={"ref": sha})
        if r.status_code == 200 and r.json().get("encoding") == "base64":
            return path, base64.b64decode(r.json()["content"]).decode(errors="replace")
        return path, None

    files: dict[str, str | None] = {}
    total = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for path, text in pool.map(fetch, wanted):
            if text is not None and total + len(text) <= max_bytes:
                files[path] = text
                total += len(text)
    return {"commit_sha": sha, "paths": list(blobs), "files": files, "truncated": bool(tree.get("truncated"))}


def read_files(installation_id: int, full_name: str, ref: str, paths: list[str]) -> dict[str, str]:
    """Fetch a few manifest files for runtime-detection previews."""
    out: dict[str, str] = {}
    with _client(installation_token(installation_id), "token") as c:
        for p in paths:
            r = c.get(f"/repos/{full_name}/contents/{p}", params={"ref": ref})
            if r.status_code == 200 and r.json().get("encoding") == "base64":
                out[p] = base64.b64decode(r.json()["content"]).decode(errors="replace")
    return out


def post_commit_status(installation_id: int, full_name: str, sha: str, state: str, description: str,
                       target_url: str | None) -> None:
    with _client(installation_token(installation_id), "token") as c:
        _check(c.post(f"/repos/{full_name}/statuses/{sha}", json={
            "state": state, "description": description[:140], "context": "rover/deploy",
            **({"target_url": target_url} if target_url else {})}))


def verify_webhook_signature(body: bytes, signature_header: str | None) -> bool:
    secret = get_settings().github_webhook_secret
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def sign_state(org_id: str, user_id: str) -> str:
    ts = str(int(time.time()))
    msg = f"{org_id}:{user_id}:{ts}"
    sig = hmac.new(get_settings().secret_key.encode(), msg.encode(), hashlib.sha256).hexdigest()[:32]
    return base64.urlsafe_b64encode(f"{msg}:{sig}".encode()).decode()


def verify_state(state: str, max_age: int = 3600) -> tuple[str, str] | None:
    try:
        org_id, user_id, ts, sig = base64.urlsafe_b64decode(state.encode()).decode().split(":")
    except Exception:
        return None
    msg = f"{org_id}:{user_id}:{ts}"
    good = hmac.new(get_settings().secret_key.encode(), msg.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(good, sig) or time.time() - int(ts) > max_age:
        return None
    return org_id, user_id
