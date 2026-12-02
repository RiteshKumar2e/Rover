"""Who may build which repository.

Rover is multi-tenant: a repository may be built when the requesting organization is entitled to it,
not because an operator listed it somewhere.

* GitHub App source: the repository must be reachable through a GitHub App installation that is linked
  to *this* organization and not suspended. The check is live: GitHub mints a token scoped to that one
  repository only if the installation can access it (``github.verify_repo_access``). It runs when the
  service is created or its repository changes, and again in the worker before every clone, so access
  removed on GitHub stops the next build.
* Public Git URL: anyone can clone a public repository, so no ownership is implied or needed; the URL
  itself is validated separately (allowed hosts, no credentials, no private addresses).
* REPOSITORY_POLICY=allowlist (opt-in, for locked-down self-hosting) additionally requires the repository
  to match TRUSTED_REPOS. It narrows the rules above; it never grants access by itself.
"""
from __future__ import annotations

import time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import GitHubInstallation, RepositoryConnection
from app.services import github as gh

# Indirection so tests can stand in for GitHub (the real call needs a registered GitHub App).
VERIFY = lambda installation_id, full_name: gh.verify_repo_access(installation_id, full_name)  # noqa: E731


def require_policy(repo_full_name: str) -> None:
    if not get_settings().repo_trusted(repo_full_name):
        raise HTTPException(403, f"{repo_full_name} is not allowed by this Rover installation's repository "
                                 "policy. Its operator restricts which repositories can be built.")


def linked_installation(db: Session, org_id: str, installation_pk: str | None) -> GitHubInstallation:
    """The installation row, only if it belongs to ``org_id`` and is usable."""
    inst = db.get(GitHubInstallation, installation_pk or "") if installation_pk else None
    if inst is None or inst.organization_id != org_id:
        raise HTTPException(409, "This service's GitHub connection was removed. Connect GitHub again "
                                 "(Integrations) and reselect the repository.")
    if inst.suspended_at is not None:
        raise HTTPException(409, f"The Rover GitHub App is suspended on {inst.account_login}. "
                                 "Unsuspend it on GitHub to deploy.")
    return inst


def http_error(exc: gh.GitHubError) -> HTTPException:
    """Translate a GitHub failure into a response the user can act on."""
    if exc.rate_limited:
        wait = max(1, round(((exc.reset_at or time.time() + 60) - time.time()) / 60))
        return HTTPException(429, f"GitHub's API rate limit was reached. Try again in about {wait} minute(s).")
    if isinstance(exc, gh.RepoAccessDenied):
        return HTTPException(403, str(exc))
    if isinstance(exc, gh.InstallationGone):
        return HTTPException(410, str(exc))
    if exc.status == 0:
        return HTTPException(502, str(exc))
    return HTTPException(502, f"GitHub request failed: {exc}")


def verify_source(db: Session, org_id: str, repo: RepositoryConnection) -> None:
    """Called before a service is saved with this repository. Raises HTTPException when not allowed."""
    require_policy(repo.repo_full_name)
    if repo.provider != "github_app":
        return
    inst = linked_installation(db, org_id, repo.installation_id)
    try:
        meta = VERIFY(inst.installation_id, repo.repo_full_name)
    except gh.GitHubError as exc:
        raise http_error(exc) from exc
    canonical = meta.get("full_name") or repo.repo_full_name
    if canonical.lower() != repo.repo_full_name.lower():  # renamed or transferred: store GitHub's name
        repo.repo_full_name = canonical
        repo.clone_url = f"https://github.com/{canonical}.git"


def check_deployable(svc) -> None:
    """Fast local checks when a deployment is requested; the worker re-verifies with GitHub before cloning."""
    repo = svc.repository
    require_policy(repo.repo_full_name)
    if repo.provider == "github_app":
        from sqlalchemy.orm import object_session

        linked_installation(object_session(svc), svc.organization_id, repo.installation_id)
