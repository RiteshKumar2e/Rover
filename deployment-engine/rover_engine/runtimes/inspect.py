"""Repository inspection: find deployable application roots (monorepo aware) and suggest config.

Works on any ``RepoView`` (a GitHub tree + fetched manifests, or a checked-out directory). It only
reads files. Each candidate carries a ``Detection`` with evidence and a confidence level.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from posixpath import dirname, join

from .detect import Detection, RepoView, _node_pm, detect, detect_node

# Files whose presence marks a directory as a possible application root.
MANIFESTS = ("Dockerfile", "package.json", "requirements.txt", "pyproject.toml", "Pipfile", "setup.py", "go.mod",
             "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "Gemfile", "composer.json", "index.html")
# Files detectors may read (fetched up front for remote inspection), relative to a root.
READ_FILES = ("Dockerfile", "package.json", ".nvmrc", ".yarnrc.yml", "angular.json", "requirements.txt",
              "pyproject.toml", "Pipfile", "setup.py", ".python-version", "runtime.txt", "manage.py", "main.py",
              "app.py", "server.py", "application.py", "wsgi.py", "asgi.py", "app/main.py", "app/__init__.py",
              "src/main.py", "src/app.py", "api/main.py", "go.mod", "Cargo.toml", "pom.xml", "build.gradle",
              "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "index.html",
              "railway.toml", "railway.json", "render.yaml", "Procfile")
# Directory names that never hold the deployable app.
IGNORED_DIRS = {"node_modules", ".git", "vendor", "dist", "build", "target", ".next", "out", "coverage", ".venv", "venv",
                "__pycache__", "test", "tests", "__tests__", "fixtures", "examples", "example", "docs", "e2e", ".github",
                "public", "static", "assets"}
LIBRARY_DIRS = ("packages/", "libs/", "lib/", "shared/", "common/")
MAX_DEPTH = 3


class SubRepo:
    """View of ``repo`` rooted at ``root``."""

    def __init__(self, repo: RepoView, root: str):
        self.repo, self.prefix = repo, (root.strip("/") + "/") if root.strip("/") else ""

    def exists(self, path: str) -> bool:
        return self.repo.exists(self.prefix + path)

    def read_text(self, path: str) -> str | None:
        return self.repo.read_text(self.prefix + path)

    def paths(self) -> list[str]:
        n = len(self.prefix)
        return [p[n:] for p in self.repo.paths() if p.startswith(self.prefix)]


@dataclass
class Candidate:
    root: str  # "" is the repository root
    detection: Detection
    score: int
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"root": self.root, "detection": self.detection.to_dict(), "score": self.score, "reasons": self.reasons}


@dataclass
class Inspection:
    candidates: list[Candidate]
    monorepo: bool
    workspace_tool: str | None
    empty: bool
    notes: list[str] = field(default_factory=list)

    @property
    def recommended(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None

    def to_dict(self) -> dict:
        return {"candidates": [c.to_dict() for c in self.candidates], "monorepo": self.monorepo,
                "workspace_tool": self.workspace_tool, "empty": self.empty, "notes": self.notes,
                "recommended_root": self.recommended.root if self.recommended else None}


def _ignored(directory: str) -> bool:
    parts = [p for p in directory.split("/") if p]
    return len(parts) > MAX_DEPTH or any(p in IGNORED_DIRS or p.startswith(".") for p in parts)


def candidate_dirs(paths: list[str]) -> list[str]:
    dirs = {dirname(p) for p in paths if p.rsplit("/", 1)[-1] in MANIFESTS}
    return sorted((d for d in dirs if not _ignored(d)), key=lambda d: (d.count("/") + bool(d), d))


def files_to_read(paths: list[str]) -> list[str]:
    """Manifest paths worth fetching for remote inspection (bounded)."""
    present = set(paths)
    out: list[str] = []
    for d in candidate_dirs(paths)[:40]:
        out += [p for p in (join(d, f) if d else f for f in READ_FILES) if p in present]
    for f in ("pnpm-workspace.yaml", "turbo.json", "nx.json", "lerna.json"):
        if f in present:
            out.append(f)
    return out


def _workspace(repo: RepoView) -> str | None:
    for tool, marker in (("pnpm", "pnpm-workspace.yaml"), ("turborepo", "turbo.json"), ("nx", "nx.json"), ("lerna", "lerna.json")):
        if repo.exists(marker):
            return tool
    try:
        pkg = json.loads(repo.read_text("package.json") or "{}")
    except json.JSONDecodeError:
        return None
    return "npm workspaces" if pkg.get("workspaces") else None


def _score(root: str, d: Detection, aggregator: bool) -> tuple[int, list[str]]:
    score, reasons = 0, []
    if not root:
        score += 30
        reasons.append("At the repository root")
    if not d.supported:
        score -= 60
        reasons.append(f"{d.runtime} is not built natively")
    score += {"high": 30, "medium": 15, "low": 0}[d.confidence]
    if d.start_command or d.runtime == "docker":
        score += 20
    if d.framework:
        score += 10
        reasons.append(f"{d.framework} app")
    if d.framework == "html" and not root:
        score -= 15  # a bare index.html in a subfolder is often docs or a demo
    if root.startswith(("apps/", "services/", "backend", "server", "api", "web", "frontend")):
        score += 10
        reasons.append("Conventional app folder")
    if root.startswith(LIBRARY_DIRS):
        score -= 25
        reasons.append("Looks like a shared library folder")
    if aggregator:
        score -= 50
        reasons.append("Workspace root without its own start command")
    return score, reasons


def inspect(repo: RepoView) -> Inspection:
    paths = repo.paths()
    if not paths:
        return Inspection([], False, None, True, ["The repository is empty"])
    tool = _workspace(repo)
    candidates: list[Candidate] = []
    root_pm = None
    if tool and repo.exists("package.json"):
        try:
            pm, ev = _node_pm(repo, json.loads(repo.read_text("package.json") or "{}"))
            root_pm = pm if ev else None
        except json.JSONDecodeError:
            pass
    if tool == "pnpm":
        root_pm = "pnpm"
    for root in candidate_dirs(paths):
        sub = SubRepo(repo, root) if root else repo
        d = detect(sub)
        if d is None:
            continue
        if root and root_pm and d.runtime == "node" and sub.exists("package.json"):
            d = detect_node(sub, pm_hint=root_pm) or d
        aggregator = not root and tool is not None and d.runtime == "node" and not d.start_command
        score, reasons = _score(root, d, aggregator)
        candidates.append(Candidate(root, d, score, reasons + [f"Found {', '.join(d.evidence[:3])}"]))
    candidates.sort(key=lambda c: (-c.score, c.root.count("/"), c.root))
    monorepo = tool is not None or len({c.root for c in candidates if c.detection.supported}) > 1
    notes = []
    if not candidates:
        notes.append("No application was recognised. Add a Dockerfile or choose a runtime and commands manually.")
    elif monorepo:
        notes.append(f"{len(candidates)} possible app folders found; pick the one this service should deploy")
    return Inspection(candidates, monorepo, tool, False, notes)
