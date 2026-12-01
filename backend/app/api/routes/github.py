from __future__ import annotations

import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, membership
from app.core.config import get_settings
from app.core.db import get_db
from app.models import GitHubInstallation, OrganizationMember, RepositoryConnection, Service, User
from app.models.base import utcnow
from app.services import deploys
from app.services import github as gh
from app.services.audit import audit, notify

router = APIRouter(prefix="/api", tags=["github"])
log = logging.getLogger("rover.github")


def _require_configured() -> None:
    if not get_settings().github_configured:
        raise HTTPException(409, "The GitHub App is not configured on this Rover installation")


def _installation(db: Session, user: User, installation_pk: str) -> GitHubInstallation:
    inst = db.get(GitHubInstallation, installation_pk)
    if inst is None:
        raise HTTPException(404, "Installation not found")
    membership(db, user, inst.organization_id)
    return inst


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
            "webhook_url": f"{s.api_url}/api/github/webhook",
            "setup_url": f"{s.api_url}/api/github/setup"}


@router.get("/github/setup")
def setup_callback(installation_id: int, state: str = "", setup_action: str = "install",
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_configured()
    parsed = gh.verify_state(state)
    if parsed is None or parsed[1] != user.id:
        raise HTTPException(400, "Invalid or expired installation state")
    org_id = parsed[0]
    membership(db, user, org_id, "admin")
    try:
        info = gh.get_installation(installation_id)
    except gh.GitHubError as exc:
        raise HTTPException(502, str(exc)) from exc
    inst = db.scalar(select(GitHubInstallation).where(GitHubInstallation.installation_id == installation_id))
    if inst and inst.organization_id != org_id:
        raise HTTPException(409, "This GitHub installation is linked to another Rover organization")
    if inst is None:
        inst = GitHubInstallation(organization_id=org_id, installation_id=installation_id,
                                  account_login=info["account"]["login"], account_type=info["account"]["type"])
        db.add(inst)
    inst.suspended_at = None
    audit(db, "github.installed", org_id=org_id, actor_id=user.id, account=info["account"]["login"])
    db.commit()
    return RedirectResponse(f"{get_settings().app_url}/dashboard/settings?github=connected", status_code=303)


@router.get("/orgs/{org_id}/github/installations")
def installations(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, org_id)
    rows = db.scalars(select(GitHubInstallation).where(GitHubInstallation.organization_id == org_id)).all()
    return [{"id": i.id, "installation_id": i.installation_id, "account_login": i.account_login,
             "account_type": i.account_type, "suspended": i.suspended_at is not None} for i in rows]


@router.get("/github/installations/{installation_pk}/repos")
def repos(installation_pk: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_configured()
    inst = _installation(db, user, installation_pk)
    try:
        return gh.list_repos(inst.installation_id)
    except gh.GitHubError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/github/installations/{installation_pk}/branches")
def branches(installation_pk: str, repo: str = Query(pattern=r"^[\w.\-]+/[\w.\-]+$"),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_configured()
    inst = _installation(db, user, installation_pk)
    try:
        return gh.list_branches(inst.installation_id, repo)
    except gh.GitHubError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/github/installations/{installation_pk}/commits")
def commits(installation_pk: str, repo: str = Query(pattern=r"^[\w.\-]+/[\w.\-]+$"),
            branch: str = Query(min_length=1, max_length=255), user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    _require_configured()
    inst = _installation(db, user, installation_pk)
    try:
        return gh.list_commits(inst.installation_id, repo, branch)
    except gh.GitHubError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/github/installations/{installation_pk}/inspect")
def inspect_repository(installation_pk: str, repo: str = Query(pattern=r"^[\w.\-]+/[\w.\-]+$"),
                       branch: str = Query(min_length=1, max_length=255),
                       commit_sha: str | None = Query(default=None, pattern=r"^[0-9a-f]{40}$"),
                       root: str | None = Query(default=None, max_length=255),
                       runtime: str | None = Query(default=None, pattern=r"^(auto|node|python|go|rust|java|docker|static)$"),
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
        raise HTTPException(502, str(exc)) from exc
    return inspection.inspect_snapshot(snap, root, runtime)


@router.post("/github/webhook", status_code=202)
async def webhook(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    body = await request.body()
    if not gh.verify_webhook_signature(body, request.headers.get("x-hub-signature-256")):
        raise HTTPException(401, "Invalid signature")
    event = request.headers.get("x-github-event", "")
    payload = json.loads(body or b"{}")
    if event == "ping":
        return {"ok": True}
    if event == "installation":
        inst = db.scalar(select(GitHubInstallation).where(
            GitHubInstallation.installation_id == payload["installation"]["id"]))
        action = payload.get("action")
        if inst:
            if action == "deleted":
                db.delete(inst)
            elif action == "suspend":
                inst.suspended_at = utcnow()
            elif action == "unsuspend":
                inst.suspended_at = None
            db.commit()
        return {"handled": action}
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
        try:
            dep = deploys.create_deployment(db, svc, trigger="git_push", actor_id=None, commit_sha=after,
                                            commit_message=message)
            started.append(dep.id)
        except HTTPException as exc:
            log.warning("auto-deploy skipped for %s: %s", svc.id, exc.detail)
            for m in db.scalars(select(OrganizationMember).where(
                    OrganizationMember.organization_id == svc.organization_id)):
                notify(db, m.user_id, "deploy.blocked", f"Auto-deploy of {svc.name} skipped", str(exc.detail),
                       org_id=svc.organization_id, link=f"/dashboard/services/{svc.id}")
            db.commit()
    return {"deployments": started}
