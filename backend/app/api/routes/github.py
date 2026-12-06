"""GitHub App connections, one or more per Rover organization.

Tenant isolation: every repository read (list, branches, commits, inspect) and every build goes through
an installation row that belongs to the caller's organization. An installation can belong to only one
organization (installation_id is unique), and linking one requires proof that the person connecting it
can access it on GitHub (see setup_callback).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, membership
from app.core.config import get_settings
from app.core.db import get_db
from app.models import Deployment, GitHubInstallation, OrganizationMember, RepositoryConnection, Service, User
from app.models.base import utcnow
from app.services import deploys
from app.services import github as gh
from app.services import state_machine as sm
from app.services.audit import audit, notify
from app.services.repo_access import http_error

router = APIRouter(prefix="/api", tags=["github"])
log = logging.getLogger("rover.github")

REPO_PARAM = Query(pattern=r"^[\w.\-]+/[\w.\-]+$")
# A connection made without GitHub user authorization must be for an installation created during that
# connection attempt (allowing for clock skew), never an older installation someone else owns.
STATE_SKEW_SECONDS = 300


def _require_configured() -> None:
    if not get_settings().github_configured:
        raise HTTPException(409, "The GitHub App is not configured on this Rover installation")


def _installation(db: Session, user: User, installation_pk: str) -> GitHubInstallation:
    inst = db.get(GitHubInstallation, installation_pk)
    if inst is None:
        raise HTTPException(404, "Installation not found")
    membership(db, user, inst.organization_id)
    return inst


def _manage_url(inst: GitHubInstallation) -> str:
    if (inst.account_type or "").lower() == "organization":
        return f"https://github.com/organizations/{inst.account_login}/settings/installations/{inst.installation_id}"
    return f"https://github.com/settings/installations/{inst.installation_id}"


def _install_dict(inst: GitHubInstallation) -> dict:
    return {"id": inst.id, "installation_id": inst.installation_id, "account_login": inst.account_login,
            "account_type": inst.account_type, "repository_selection": inst.repository_selection,
            "suspended": inst.suspended_at is not None, "manage_url": _manage_url(inst),
            "connected_at": inst.created_at.isoformat() if inst.created_at else None}


def _notify_org(db: Session, org_id: str, kind: str, title: str, body: str, link: str | None = None) -> None:
    for m in db.scalars(select(OrganizationMember).where(OrganizationMember.organization_id == org_id)):
        notify(db, m.user_id, kind, title, body, org_id=org_id, link=link)


def _services_using(db: Session, inst: GitHubInstallation, repos: set[str] | None = None) -> list[Service]:
    q = select(Service).join(RepositoryConnection).where(
        RepositoryConnection.provider == "github_app", RepositoryConnection.installation_id == inst.id,
        Service.deleted_at.is_(None))
    rows = db.scalars(q).all()
    if repos is None:
        return list(rows)
    wanted = {r.lower() for r in repos}
    return [s for s in rows if s.repository.repo_full_name.lower() in wanted]


def _detach(db: Session, inst: GitHubInstallation, reason: str) -> None:
    """Forget an installation. Services keep their repository and history; they stop building until
    the account is connected again (they are re-attached automatically then)."""
    affected = _services_using(db, inst)
    for svc in affected:
        svc.repository.installation_id = None
    if affected:
        names = ", ".join(s.name for s in affected[:5]) + ("…" if len(affected) > 5 else "")
        _notify_org(db, inst.organization_id, "github.disconnected", f"GitHub disconnected: {inst.account_login}",
                    f"{reason} Deploys of {names} are paused until you connect {inst.account_login} again.",
                    "/dashboard/integrations")
    db.delete(inst)


def _reattach(db: Session, inst: GitHubInstallation) -> int:
    """After reconnecting an account, relink this org's services whose connection was removed earlier.
    Safe: the worker re-verifies access with GitHub before every build."""
    owner = inst.account_login.lower()
    orphans = db.scalars(select(RepositoryConnection).join(Service).where(
        Service.organization_id == inst.organization_id, Service.deleted_at.is_(None),
        RepositoryConnection.provider == "github_app", RepositoryConnection.installation_id.is_(None))).all()
    n = 0
    for rc in orphans:
        if rc.repo_full_name.split("/")[0].lower() == owner:
            rc.installation_id = inst.id
            n += 1
    return n


def _apply_github_info(inst: GitHubInstallation, info: dict) -> None:
    account = info.get("account") or {}
    inst.account_login = account.get("login") or inst.account_login
    inst.account_type = account.get("type") or inst.account_type
    inst.account_id = account.get("id") or inst.account_id
    inst.repository_selection = info.get("repository_selection") or inst.repository_selection
    inst.suspended_at = utcnow() if info.get("suspended_at") else None


def _parse_time(value: str | None) -> float | None:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


@router.get("/github/status")
def status(org_id: str | None = None, user: User = Depends(current_user)):
    s = get_settings()
    missing = [k for k, v in {"GITHUB_APP_ID": s.github_app_id, "GITHUB_APP_SLUG": s.github_app_slug,
                              "GITHUB_APP_PRIVATE_KEY": s.github_app_private_key,
                              "GITHUB_WEBHOOK_SECRET": s.github_webhook_secret}.items() if not v]
    install_url = None
    if not missing and org_id:
        install_url = (f"https://github.com/apps/{s.github_app_slug}/installations/new"
                       f"?state={gh.sign_state(org_id, user.id)}")
    return {"configured": not missing, "missing": missing, "install_url": install_url,
            "app_url": f"https://github.com/apps/{s.github_app_slug}" if s.github_app_slug else None,
            "webhook_url": f"{s.api_url}/api/github/webhook",
            "setup_url": f"{s.api_url}/api/github/setup",
            "ownership_check": "github_user" if s.github_app_oauth_configured else "fresh_installation",
            "repository_policy": s.repository_policy}


def _redirect(result: str) -> RedirectResponse:
    return RedirectResponse(f"{get_settings().app_url}/dashboard/integrations?github={result}", status_code=303)


@router.get("/github/setup")
def setup_callback(installation_id: int | None = None, state: str = "", setup_action: str = "install",
                   code: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_configured()
    if setup_action == "request":  # an org member asked their GitHub org owner to approve the install
        return _redirect("requested")
    if installation_id is None:
        raise HTTPException(400, "GitHub did not send an installation id")
    existing = db.scalar(select(GitHubInstallation).where(GitHubInstallation.installation_id == installation_id))
    parsed = gh.verify_state(state) if state else None
    if parsed is None or parsed[1] != user.id:
        # GitHub's own "Configure" page (repository access changes) redirects here without Rover's state.
        if existing is not None:
            membership(db, user, existing.organization_id)
            try:
                _apply_github_info(existing, gh.get_installation(installation_id))
            except gh.GitHubError as exc:
                raise http_error(exc) from exc
            db.commit()
            return _redirect("updated")
        raise HTTPException(400, "This GitHub connection link expired or was opened by another Rover user. "
                                 "Start again from Integrations > Connect GitHub.")
    org_id = parsed[0]
    membership(db, user, org_id, "admin")
    if existing is not None and existing.organization_id != org_id:
        raise HTTPException(409, "This GitHub account is already connected to another Rover organization. "
                                 "Disconnect it there first.")
    try:
        info = gh.get_installation(installation_id)
    except gh.GitHubError as exc:
        raise http_error(exc) from exc

    if existing is None:
        # Prove the caller may link this installation, so nobody can attach someone else's id.
        s = get_settings()
        if s.github_app_oauth_configured:
            if not code:
                raise HTTPException(400, "GitHub did not return a user authorization code. The operator must enable "
                                         "\"Request user authorization (OAuth) during installation\" on the GitHub App.")
            try:
                allowed = gh.user_can_access_installation(code, installation_id)
            except gh.GitHubError as exc:
                if exc.status == 400:  # code expired, reused or forged
                    raise HTTPException(403, "GitHub could not confirm your authorization. Connect GitHub again.") from exc
                raise http_error(exc) from exc
            if not allowed:
                raise HTTPException(403, "Your GitHub account does not have access to that installation.")
        else:
            created = _parse_time(info.get("created_at"))
            if created is None or created < gh.state_issued_at(state) - STATE_SKEW_SECONDS:
                raise HTTPException(403, "That GitHub installation already existed before this connection attempt, "
                                         "so Rover cannot confirm it is yours. Uninstall the Rover app on GitHub "
                                         "and connect again, or ask the operator to set GITHUB_APP_CLIENT_ID.")
        existing = GitHubInstallation(organization_id=org_id, installation_id=installation_id,
                                      account_login=info["account"]["login"], connected_by_id=user.id)
        db.add(existing)
    _apply_github_info(existing, info)
    db.flush()
    relinked = _reattach(db, existing)
    audit(db, "github.installed", org_id=org_id, actor_id=user.id, account=existing.account_login,
          selection=existing.repository_selection, relinked_services=relinked)
    db.commit()
    return _redirect("connected")


@router.get("/orgs/{org_id}/github/installations")
def installations(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    rows = db.scalars(select(GitHubInstallation).where(GitHubInstallation.organization_id == org_id)
                      .order_by(GitHubInstallation.created_at)).all()
    return [_install_dict(i) for i in rows]


@router.delete("/github/installations/{installation_pk}", status_code=204)
def disconnect(installation_pk: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Unlink from this Rover organization. The app stays installed on GitHub (remove it there to revoke)."""
    inst = db.get(GitHubInstallation, installation_pk)
    if inst is None:
        raise HTTPException(404, "Installation not found")
    membership(db, user, inst.organization_id, "admin")
    audit(db, "github.disconnected", org_id=inst.organization_id, actor_id=user.id, account=inst.account_login)
    _detach(db, inst, f"{user.name or user.email} disconnected the GitHub account.")
    db.commit()


@router.get("/github/installations/{installation_pk}/repos")
def repos(installation_pk: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_configured()
    inst = _installation(db, user, installation_pk)
    if inst.suspended_at is not None:
        raise HTTPException(409, f"The Rover GitHub App is suspended on {inst.account_login}. Unsuspend it on GitHub.")
    try:
        return gh.list_repos(inst.installation_id)
    except gh.GitHubError as exc:
        raise http_error(exc) from exc


@router.get("/github/installations/{installation_pk}/branches")
def branches(installation_pk: str, repo: str = REPO_PARAM, user: User = Depends(current_user),
             db: Session = Depends(get_db)):
    _require_configured()
    inst = _installation(db, user, installation_pk)
    try:
        return gh.list_branches(inst.installation_id, repo)
    except gh.GitHubError as exc:
        raise http_error(exc) from exc


@router.get("/github/installations/{installation_pk}/commits")
def commits(installation_pk: str, repo: str = REPO_PARAM,
            branch: str = Query(min_length=1, max_length=255), user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    _require_configured()
    inst = _installation(db, user, installation_pk)
    try:
        return gh.list_commits(inst.installation_id, repo, branch)
    except gh.GitHubError as exc:
        raise http_error(exc) from exc


@router.get("/github/installations/{installation_pk}/inspect")
def inspect_repository(installation_pk: str, repo: str = REPO_PARAM,
                       branch: str = Query(min_length=1, max_length=255),
                       commit_sha: str | None = Query(default=None, pattern=r"^[0-9a-f]{40}$"),
                       root: str | None = Query(default=None, max_length=255),
                       runtime: str | None = Query(default=None, pattern=r"^(auto|node|python|go|rust|java|docker)$"),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Suggest root directory, runtime and commands for a repository commit (reads files, runs nothing)."""
    from app.services import inspection

    _require_configured()
    inst = _installation(db, user, installation_pk)
    if root and (".." in root.split("/") or root.startswith(("~", "/")) or "\\" in root):
        raise HTTPException(422, "Root directory must stay inside the repository")
    try:
        snap = inspection.snapshot(db, inst.installation_id, repo, branch, commit_sha)
    except gh.GitHubError as exc:
        raise http_error(exc) from exc
    return inspection.inspect_snapshot(snap, root, runtime)


def _installation_event(db: Session, event: str, payload: dict) -> dict:
    data = payload.get("installation") or {}
    inst = db.scalar(select(GitHubInstallation).where(GitHubInstallation.installation_id == data.get("id", -1)))
    action = payload.get("action")
    if inst is None:  # created on GitHub but not (yet) linked through Rover's connect flow: nothing to do
        return {"handled": action, "linked": False}
    if data.get("repository_selection"):
        inst.repository_selection = data["repository_selection"]
    if event == "installation":
        if action == "deleted":
            _detach(db, inst, f"The Rover app was uninstalled from {inst.account_login} on GitHub.")
        elif action == "suspend":
            inst.suspended_at = utcnow()
            _notify_org(db, inst.organization_id, "github.suspended", f"GitHub suspended: {inst.account_login}",
                        "The Rover app was suspended on GitHub. Deploys from its repositories are paused.",
                        "/dashboard/integrations")
        elif action == "unsuspend":
            inst.suspended_at = None
    elif event == "installation_repositories" and action == "removed":
        removed = {r.get("full_name", "") for r in payload.get("repositories_removed") or []}
        affected = _services_using(db, inst, removed)
        if affected:
            names = ", ".join(sorted({s.repository.repo_full_name for s in affected}))
            _notify_org(db, inst.organization_id, "github.repo_removed", "GitHub repository access removed",
                        f"Rover can no longer read {names}. Deploys of {', '.join(s.name for s in affected)} will "
                        "fail until access is granted again on GitHub.", "/dashboard/integrations")
    db.commit()
    return {"handled": action}


def _already_deploying(db: Session, svc: Service, sha: str) -> bool:
    if len(sha) != 40:
        return False
    rows = db.scalars(select(Deployment).where(Deployment.service_id == svc.id, Deployment.commit_sha == sha,
                                               Deployment.status.in_((*sm.IN_PROGRESS, sm.LIVE)))).all()
    return any(d.status in sm.IN_PROGRESS or d.id == svc.current_deployment_id for d in rows)


@router.post("/github/webhook", status_code=202)
async def webhook(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    body = await request.body()
    if not gh.verify_webhook_signature(body, request.headers.get("x-hub-signature-256")):
        raise HTTPException(401, "Invalid signature")
    event = request.headers.get("x-github-event", "")
    try:
        payload = json.loads(body or b"{}")
    except ValueError as exc:
        raise HTTPException(400, "Invalid JSON") from exc
    if event == "ping":
        return {"ok": True}
    # Everything below talks to Turso (~200 ms per round trip) and Redis with blocking clients: run it in the
    # threadpool so a burst of pushes never stalls the event loop that serves every other request.
    return await run_in_threadpool(_handle_event, db, background, event, payload)


def _handle_event(db: Session, background: BackgroundTasks, event: str, payload: dict) -> dict:
    if event in ("installation", "installation_repositories"):
        return _installation_event(db, event, payload)
    if event != "push":
        return {"ignored": event}

    ref = payload.get("ref", "")
    after = payload.get("after", "")
    if not ref.startswith("refs/heads/") or payload.get("deleted") or set(after) == {"0"}:
        return {"ignored": "not a branch update"}
    branch = ref.removeprefix("refs/heads/")
    full_name = payload["repository"]["full_name"]
    message = ((payload.get("head_commit") or {}).get("message") or "").splitlines()[0][:500] if payload.get("head_commit") else None
    inst_row = db.scalar(select(GitHubInstallation).where(
        GitHubInstallation.installation_id == (payload.get("installation") or {}).get("id", -1)))
    if inst_row is None:
        return {"ignored": "unknown installation"}
    # Only services connected through *this* installation (so its organization) react to the push.
    services = db.scalars(select(Service).join(RepositoryConnection).where(
        RepositoryConnection.provider == "github_app", RepositoryConnection.installation_id == inst_row.id,
        RepositoryConnection.repo_full_name == full_name, RepositoryConnection.branch == branch,
        Service.deleted_at.is_(None))).all()
    manual = [svc.id for svc in services if not svc.auto_deploy]
    if manual and len(after) == 40:
        from app.services import inspection

        # Suggestions only; deploying services refresh theirs during the build.
        background.add_task(inspection.refresh_suggestions, manual, inst_row.installation_id, full_name, after)
    started = []
    for svc in [s for s in services if s.auto_deploy]:
        if _already_deploying(db, svc, after):
            # GitHub redelivers events it thinks timed out, and a captured signed payload can be replayed:
            # never start a second build of a commit that is already building or already live.
            log.info("push %s for %s ignored: commit already in progress or live", after[:12], svc.id)
            continue
        try:
            dep = deploys.create_deployment(db, svc, trigger="git_push", actor_id=None, commit_sha=after,
                                            commit_message=message)
            started.append(dep.id)
        except HTTPException as exc:
            log.warning("auto-deploy skipped for %s: %s", svc.id, exc.detail)
            _notify_org(db, svc.organization_id, "deploy.blocked", f"Auto-deploy of {svc.name} skipped",
                        str(exc.detail), f"/dashboard/services/{svc.id}")
            db.commit()
    return {"deployments": started}
