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
    """A GitHub API call failed. ``status`` is the HTTP status (0 = GitHub unreachable)."""

    def __init__(self, message: str, status: int = 0, *, rate_limited: bool = False, reset_at: int | None = None):
        super().__init__(message)
        self.status, self.rate_limited, self.reset_at = status, rate_limited, reset_at


class RepoAccessDenied(GitHubError):
    """The installation cannot (or can no longer) access the repository."""


class InstallationGone(GitHubError):
    """The installation was uninstalled on GitHub (or never belonged to this App)."""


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


class _Client(httpx.Client):
    """httpx client whose network failures surface as a readable GitHubError."""

    def send(self, request, **kw):  # type: ignore[override]
        try:
            return super().send(request, **kw)
        except httpx.HTTPError as exc:
            raise GitHubError(f"Could not reach GitHub ({type(exc).__name__}). Try again in a moment.") from exc


def _client(token: str, kind: str = "Bearer") -> httpx.Client:
    return _Client(base_url=get_settings().github_api_url, timeout=15, headers={
        "Authorization": f"{kind} {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "rover-platform"})


def _check(resp: httpx.Response) -> httpx.Response:
    if resp.status_code < 400:
        return resp
    try:
        message = resp.json().get("message", "") if resp.content else ""
    except ValueError:
        message = resp.text[:200]
    remaining = resp.headers.get("x-ratelimit-remaining")
    if resp.status_code == 429 or (resp.status_code == 403 and (remaining == "0" or "rate limit" in message.lower())):
        reset = resp.headers.get("x-ratelimit-reset")
        raise GitHubError(f"GitHub API rate limit reached: {message}", resp.status_code, rate_limited=True,
                          reset_at=int(reset) if reset and reset.isdigit() else None)
    raise GitHubError(f"GitHub API {resp.status_code}: {message}", resp.status_code)


def get_installation(installation_id: int) -> dict:
    with _client(app_jwt()) as c:
        r = c.get(f"/app/installations/{installation_id}")
    if r.status_code == 404:
        raise InstallationGone(f"GitHub installation {installation_id} does not exist for this App", 404)
    return _check(r).json()


def installation_token(installation_id: int, repository: str | None = None) -> str:
    """Short-lived (1h) installation token. Never persisted.

    With ``repository`` ("owner/repo") the token is scoped to that single repository with read-only
    contents, and GitHub refuses to mint it unless the installation can access that repository, so
    minting it is the authoritative access check.
    """
    body = None
    if repository:
        body = {"repositories": [repository.split("/", 1)[1]], "permissions": {"contents": "read", "metadata": "read"}}
    with _client(app_jwt()) as c:
        r = c.post(f"/app/installations/{installation_id}/access_tokens", json=body)
    if r.status_code == 404:
        raise InstallationGone("The Rover GitHub App was uninstalled from this GitHub account. Connect GitHub again.", 404)
    if repository and r.status_code == 422:
        raise RepoAccessDenied(f"Rover's GitHub connection has no access to {repository}. Grant it on GitHub "
                               "(Settings > Applications > Rover > Configure > Repository access), then retry.", 422)
    return _check(r).json()["token"]


def verify_repo_access(installation_id: int, full_name: str) -> dict:
    """Confirm ``installation_id`` can access ``full_name`` and return its metadata.

    Raises RepoAccessDenied when it cannot (never granted, removed later, or another account's repo).
    An installation only ever covers repositories of its own GitHub account, so this also proves the
    repository belongs to the connected account.
    """
    token = installation_token(installation_id, repository=full_name)
    with _client(token, "token") as c:
        r = c.get(f"/repos/{full_name}")
    if r.status_code in (403, 404) and r.headers.get("x-ratelimit-remaining") != "0":
        raise RepoAccessDenied(f"Rover's GitHub connection has no access to {full_name}.", r.status_code)
    data = _check(r).json()
    return {"full_name": data.get("full_name") or full_name, "private": bool(data.get("private")),
            "default_branch": data.get("default_branch") or "main", "archived": bool(data.get("archived"))}


def list_repos(installation_id: int, max_pages: int = 10) -> list[dict]:
    """Every repository the installation can access (paginated, at most max_pages * 100)."""
    out: list[dict] = []
    with _client(installation_token(installation_id), "token") as c:
        for page in range(1, max_pages + 1):
            data = _check(c.get("/installation/repositories", params={"per_page": 100, "page": page})).json()
            batch = data.get("repositories", [])
            for r in batch:
                out.append({"full_name": r["full_name"], "owner": (r.get("owner") or {}).get("login") or r["full_name"].split("/")[0],
                            "private": bool(r["private"]),
                            "visibility": r.get("visibility") or ("private" if r["private"] else "public"),
                            "default_branch": r.get("default_branch") or "main",
                            "updated_at": r.get("pushed_at") or r.get("updated_at"), "archived": bool(r.get("archived"))})
            if len(batch) < 100 or len(out) >= data.get("total_count", 0):
                break
    return out


def user_can_access_installation(code: str, installation_id: int) -> bool:
    """Exchange the App's user-authorization ``code`` and check this GitHub user can see the installation.

    This stops someone linking another person's installation id to their own Rover organization.
    The user token is used once here and discarded.
    """
    s = get_settings()
    with _Client(timeout=15, headers={"Accept": "application/json", "User-Agent": "rover-platform"}) as c:
        tok = c.post("https://github.com/login/oauth/access_token", data={
            "client_id": s.github_app_client_id, "client_secret": s.github_app_client_secret, "code": code}).json()
    access = tok.get("access_token")
    if not access:
        raise GitHubError(tok.get("error_description") or "GitHub did not return a user token", 400)
    with _client(access) as c:
        for page in range(1, 11):
            data = _check(c.get("/user/installations", params={"per_page": 100, "page": page})).json()
            items = data.get("installations", [])
            if any(i.get("id") == installation_id for i in items):
                return True
            if len(items) < 100:
                return False
    return False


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


def state_issued_at(state: str) -> int:
    """Unix time a (verified) state was signed."""
    return int(base64.urlsafe_b64decode(state.encode()).decode().split(":")[2])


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
