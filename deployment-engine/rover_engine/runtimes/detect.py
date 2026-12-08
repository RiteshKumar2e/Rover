"""Modular runtime detection.

Each detector inspects a repository snapshot (a ``RepoView``) rooted at an application directory
and returns a ``Detection`` or ``None``. Detection only *reads* files; nothing from the repository
is executed. Add a runtime by writing a detector and registering it in ``DETECTORS``.
"""
from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from rover_engine.builders.dockerfile_gen import spa_start_command

DEFAULT_PORT = 10000
# Runtimes Rover can build and run itself (others deploy through a Dockerfile).
SUPPORTED_RUNTIMES = ("node", "python", "go", "rust", "java", "docker")


class RepoView(Protocol):
    def exists(self, path: str) -> bool: ...
    def read_text(self, path: str) -> str | None: ...
    def paths(self) -> list[str]: ...


class DirectoryRepo:
    """RepoView over a checked-out directory (confined to the root)."""

    SKIP = {".git", "node_modules", "vendor", "target", "dist", "build", ".venv", "venv", "__pycache__"}

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def _safe(self, path: str) -> Path | None:
        p = (self.root / path).resolve()
        return p if p == self.root or self.root in p.parents else None

    def exists(self, path: str) -> bool:
        p = self._safe(path)
        return bool(p and p.exists())

    def read_text(self, path: str) -> str | None:
        p = self._safe(path)
        if not p or not p.is_file() or p.stat().st_size > 1_000_000:
            return None
        return p.read_text(encoding="utf-8", errors="replace")

    def paths(self) -> list[str]:
        out: list[str] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            rel = Path(dirpath).relative_to(self.root)
            dirnames[:] = [d for d in dirnames if d not in self.SKIP and len(rel.parts) < 4]
            out += [(rel / f).as_posix() for f in filenames]
            if len(out) > 5000:
                break
        return out


class DictRepo:
    """RepoView over an in-memory mapping (GitHub API inspection and tests).
    ``listing`` may include paths whose content was not fetched (value None)."""

    def __init__(self, files: dict[str, str | None], listing: list[str] | None = None):
        self.files = files
        self.listing = listing if listing is not None else list(files)

    def exists(self, path: str) -> bool:
        return path in self.files or path in self.listing

    def read_text(self, path: str) -> str | None:
        return self.files.get(path)

    def paths(self) -> list[str]:
        return self.listing


@dataclass
class Detection:
    runtime: str
    framework: str | None = None
    language_version: str | None = None
    package_manager: str | None = None
    build_command: str = ""
    start_command: str = ""
    publish_directory: str = ""
    port: int = DEFAULT_PORT
    notes: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    confidence: str = "high"  # high | medium | low
    supported: bool = True
    http: bool = True  # False when no web server was found (e.g. a CLI or worker)

    def to_dict(self) -> dict:
        return asdict(self)


def _present(repo: RepoView, *names: str) -> list[str]:
    return [n for n in names if repo.exists(n)]


# ---- Docker ---------------------------------------------------------------------------------
def detect_docker(repo: RepoView) -> Detection | None:
    text = repo.read_text("Dockerfile")
    if text is None and not repo.exists("Dockerfile"):
        return None
    text = text or ""
    port = DEFAULT_PORT
    m = re.search(r"^\s*EXPOSE\s+(\d+)", text, re.MULTILINE | re.IGNORECASE)
    if m:
        port = int(m.group(1))
    args = re.findall(r"^\s*ARG\s+([A-Za-z_][A-Za-z0-9_]*)", text, re.MULTILINE | re.IGNORECASE)
    notes = ["The Dockerfile's CMD/ENTRYPOINT starts the app; no build or start command needed"]
    if args:
        notes.append(f"Build arguments declared: {', '.join(args)}")
    if not m:
        notes.append(f"No EXPOSE found; Rover will route to port {DEFAULT_PORT} (set PORT in your app)")
    return Detection(runtime="docker", port=port, notes=notes, evidence=["Dockerfile"])


# ---- Node.js ---------------------------------------------------------------------------------
# Front-end build tools and the folder their production build writes. These apps run as Node.js web
# services (Rover's spa_server.mjs serves the folder); Rover has no static-site hosting.
SPA_FRAMEWORKS = {"vite": "dist", "react-scripts": "build", "@angular/cli": "dist", "astro": "dist",
                  "@vue/cli-service": "dist", "@sveltejs/kit": "build", "parcel": "dist"}
NODE_SERVER_FRAMEWORKS = ("next", "@nestjs/core", "fastify", "express", "koa", "hono", "@remix-run/serve", "nuxt")


def _node_pm(repo: RepoView, pkg: dict) -> tuple[str, list[str]]:
    declared = str(pkg.get("packageManager") or "")
    for name, lock in (("pnpm", "pnpm-lock.yaml"), ("yarn", "yarn.lock"), ("bun", "bun.lock"), ("bun", "bun.lockb"),
                       ("npm", "package-lock.json")):
        if repo.exists(lock):
            return name, [lock]
    for name in ("pnpm", "yarn", "bun", "npm"):
        if declared.startswith(name + "@"):
            return name, ["package.json (packageManager)"]
    return "npm", []


def _node_install(pm: str, repo: RepoView, pkg: dict) -> str:
    if pm == "pnpm":
        return "pnpm install --frozen-lockfile" if repo.exists("pnpm-lock.yaml") else "pnpm install"
    if pm == "yarn":
        berry = repo.exists(".yarnrc.yml") or re.match(r"yarn@[2-9]", str(pkg.get("packageManager") or ""))
        if not repo.exists("yarn.lock"):
            return "yarn install"
        return "yarn install --immutable" if berry else "yarn install --frozen-lockfile"
    if pm == "bun":
        return "bun install --frozen-lockfile" if (repo.exists("bun.lock") or repo.exists("bun.lockb")) else "bun install"
    return "npm ci" if repo.exists("package-lock.json") else "npm install"


def _node_run(pm: str, script: str) -> str:
    if pm == "npm":
        return "npm start" if script == "start" else f"npm run {script}"
    if pm == "yarn":
        return f"yarn {script}"
    return f"{pm} run {script}"


def detect_node(repo: RepoView, pm_hint: str | None = None) -> Detection | None:
    """``pm_hint``: package manager of the enclosing workspace (its lockfile sits above this folder)."""
    raw = repo.read_text("package.json")
    if raw is None:
        return None
    try:
        pkg = json.loads(raw)
    except json.JSONDecodeError:
        return Detection(runtime="node", confidence="low", evidence=["package.json"],
                         notes=["package.json could not be parsed"])
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    scripts: dict = pkg.get("scripts", {}) or {}
    pm, pm_evidence = _node_pm(repo, pkg)
    if pm_hint and not pm_evidence:
        pm, pm_evidence = pm_hint, [f"workspace uses {pm_hint}"]
    evidence = ["package.json", *pm_evidence]
    workspace_deps = sorted(k for k, v in deps.items() if str(v).startswith("workspace:"))
    version = (pkg.get("engines") or {}).get("node")
    if not version and repo.read_text(".nvmrc"):
        version = repo.read_text(".nvmrc").strip()
        evidence.append(".nvmrc")
    install = _node_install(pm, repo, pkg)
    build = f"{install} && {_node_run(pm, 'build')}" if "build" in scripts else install
    server = next((f for f in NODE_SERVER_FRAMEWORKS if f in deps), None)
    spa = next((f for f in SPA_FRAMEWORKS if f in deps), None)
    evidence += _present(repo, "vite.config.ts", "vite.config.js", "vite.config.mjs", "angular.json", "astro.config.mjs",
                         "next.config.js", "next.config.mjs", "next.config.ts", "nest-cli.json")

    if spa and not server and "start" not in scripts:
        # A front-end build (React/Vite, Vue, Angular, ...) runs as a Node.js web service: Rover's own
        # production server (spa_server.mjs) serves the build output on $PORT with SPA fallback routing.
        publish = SPA_FRAMEWORKS[spa]
        if spa == "@angular/cli":
            try:
                ang = json.loads(repo.read_text("angular.json") or "{}")
                project = next(iter(ang.get("projects", {})), None)
                out = ang["projects"][project]["architect"]["build"]["options"].get("outputPath") if project else None
                if isinstance(out, str):
                    publish = out + ("/browser" if "application" in str(ang["projects"][project]["architect"]["build"].get("builder", "")) else "")
            except (KeyError, TypeError, json.JSONDecodeError, StopIteration):
                pass
        if "build" not in scripts:
            publish = "."
        notes = [f"Served by Rover's Node.js production server from {publish}/ (SPA fallback to index.html)"]
        if "build" not in scripts:
            notes.append("No build script found; the folder is served as-is")
        return _workspace_note(workspace_deps, Detection(runtime="node", framework=spa, language_version=version, package_manager=pm,
                         build_command=build, start_command=spa_start_command(publish), publish_directory=publish,
                         evidence=evidence, notes=notes, http=True))

    notes: list[str] = []
    if server == "next":
        config = next((repo.read_text(f) for f in ("next.config.js", "next.config.mjs", "next.config.ts")
                       if repo.exists(f)), "") or ""
        if re.search(r"output\s*:\s*['\"]export['\"]", config):
            # `next start` refuses an exported build; serve out/ with Rover's Node.js server instead.
            return _workspace_note(workspace_deps, Detection(
                runtime="node", framework="next", language_version=version, package_manager=pm, build_command=build,
                start_command=spa_start_command("out"), publish_directory="out", evidence=evidence, http=True,
                notes=["next.config uses output: 'export'; Rover's Node.js server serves the exported out/ folder"]))
    if "start" in scripts:
        start = _node_run(pm, "start")
    elif server == "next":
        # No start script: run Next's production server directly (honours $PORT), without editing the project.
        # --no-install: always the project's own next, never a version downloaded at start-up.
        start = {"npm": "npx --no-install next start", "yarn": "yarn next start", "pnpm": "pnpm exec next start",
                 "bun": "bunx next start"}.get(pm, "npx --no-install next start")
        notes = ["No \"start\" script in package.json; Rover runs `next start` (server rendering, API routes)"]
    elif pkg.get("main") and repo.exists(pkg["main"]):
        start = f"node {pkg['main']}"
    else:
        entry = next((f for f in ("server.js", "index.js", "app.js", "src/index.js", "dist/index.js") if repo.exists(f)), None)
        start = f"node {entry}" if entry else ""
        if not entry:
            notes.append("No start script or entry file found; enter a start command")
    framework = {"@nestjs/core": "nestjs", "@remix-run/serve": "remix"}.get(server or "", server)
    return _workspace_note(workspace_deps, Detection(
        runtime="node", framework=framework, language_version=version, package_manager=pm, build_command=build,
        start_command=start, evidence=evidence, notes=notes, confidence="high" if start else "medium",
        http=bool(server) or "start" in scripts))


def _workspace_note(workspace_deps: list[str], d: Detection) -> Detection:
    if workspace_deps:
        d.notes.append(f"Depends on workspace packages ({', '.join(workspace_deps[:3])}). Rover installs from the "
                       "workspace root (its lockfile and packages) and builds and runs this folder")
    return d


# ---- Python ----------------------------------------------------------------------------------
_ENTRY_CANDIDATES = ("main.py", "app.py", "server.py", "application.py", "wsgi.py", "asgi.py", "manage.py",
                     "app/main.py", "app/__init__.py", "src/main.py", "src/app.py", "api/main.py", "backend/main.py")


def _python_deps(repo: RepoView) -> tuple[str, str, str, list[str]]:
    """(dependency text, install command, package manager, evidence)."""
    if repo.exists("uv.lock") and repo.exists("pyproject.toml"):
        return ((repo.read_text("pyproject.toml") or "").lower(),
                "pip install uv && uv export --frozen --no-dev --no-hashes -o /tmp/requirements.txt && pip install -r /tmp/requirements.txt",
                "uv", ["pyproject.toml", "uv.lock"])
    if repo.exists("poetry.lock") and repo.exists("pyproject.toml"):
        return ((repo.read_text("pyproject.toml") or "").lower(),
                "pip install poetry poetry-plugin-export && poetry export --without-hashes -o /tmp/requirements.txt && pip install -r /tmp/requirements.txt",
                "poetry", ["pyproject.toml", "poetry.lock"])
    if repo.exists("requirements.txt"):
        return (repo.read_text("requirements.txt") or "").lower(), "pip install -r requirements.txt", "pip", ["requirements.txt"]
    if repo.exists("Pipfile"):
        # --deploy aborts without Pipfile.lock ("--system is intended to be used for Pipfile installation"):
        # enforce the lock when there is one, otherwise install straight from the Pipfile.
        install = ("pipenv install --system --deploy" if repo.exists("Pipfile.lock")
                   else "pipenv install --system --skip-lock")
        return ((repo.read_text("Pipfile") or "").lower(), f"pip install pipenv && {install}",
                "pipenv", ["Pipfile"] + _present(repo, "Pipfile.lock"))
    if repo.exists("pyproject.toml"):
        raw = repo.read_text("pyproject.toml") or ""
        deps = raw
        try:
            data = tomllib.loads(raw)
            deps = " ".join(data.get("project", {}).get("dependencies", []))
            deps += " " + " ".join((data.get("tool", {}).get("poetry", {}).get("dependencies", {}) or {}).keys())
        except tomllib.TOMLDecodeError:
            pass
        return deps.lower(), "pip install .", "pip", ["pyproject.toml"]
    if repo.exists("setup.py"):
        return (repo.read_text("setup.py") or "").lower(), "pip install .", "pip", ["setup.py"]
    return "", "", "", []


def _find_app(repo: RepoView, constructor: str) -> tuple[str, str] | None:
    """Find `<var> = FastAPI(` / `Flask(` in likely entry files -> (module, variable)."""
    pattern = re.compile(rf"^\s*(\w+)\s*(?::[^=]+)?=\s*{constructor}\(", re.MULTILINE)
    for path in _ENTRY_CANDIDATES:
        text = repo.read_text(path)
        if text and (m := pattern.search(text)):
            module = path[:-3].replace("/", ".").removesuffix(".__init__")
            return module, m.group(1)
    return None


def _guess_app(repo: RepoView) -> str | None:
    """Fallback when no constructor line was readable: first existing conventional entry file."""
    for path in ("main.py", "app.py", "app/main.py", "src/main.py", "api/main.py"):
        if repo.exists(path):
            return path[:-3].replace("/", ".")
    return None


def detect_python(repo: RepoView) -> Detection | None:
    if not _present(repo, "requirements.txt", "pyproject.toml", "Pipfile", "setup.py"):
        return None
    deps, install, pm, evidence = _python_deps(repo)
    version = (repo.read_text(".python-version") or "").strip() or None
    if version:
        evidence.append(".python-version")
    rt = (repo.read_text("runtime.txt") or "").strip()
    if not version and rt.startswith("python-"):
        version = rt.removeprefix("python-")
        evidence.append("runtime.txt")
    port = "${PORT}"
    if "django" in deps and repo.exists("manage.py"):
        manage = repo.read_text("manage.py") or ""
        m = re.search(r"['\"]([\w.]+)\.settings['\"]", manage)
        evidence.append("manage.py")
        if m:
            return Detection(runtime="python", framework="django", language_version=version, package_manager=pm,
                             build_command=install, evidence=evidence,
                             # Migrations first, like a release step: a new database gets its tables before traffic.
                             start_command=f"python manage.py migrate --noinput && "
                                           f"gunicorn {m.group(1)}.wsgi:application --bind 0.0.0.0:{port}")
        return Detection(runtime="python", framework="django", language_version=version, package_manager=pm,
                         build_command=install, evidence=evidence, confidence="medium",
                         notes=["Could not read the settings module from manage.py; enter the start command"])
    if "fastapi" in deps:
        found = _find_app(repo, "FastAPI")
        if found:
            evidence.append(found[0].replace(".", "/") + ".py")
            return Detection(runtime="python", framework="fastapi", language_version=version, package_manager=pm,
                             build_command=install, evidence=evidence,
                             start_command=f"uvicorn {found[0]}:{found[1]} --host 0.0.0.0 --port {port}")
        if guess := _guess_app(repo):
            return Detection(runtime="python", framework="fastapi", language_version=version, package_manager=pm,
                             build_command=install, evidence=evidence + [guess.replace(".", "/") + ".py"],
                             start_command=f"uvicorn {guess}:app --host 0.0.0.0 --port {port}", confidence="medium",
                             notes=[f"Assumed the app object is `app` in {guess.replace('.', '/')}.py; check the start command"])
        return Detection(runtime="python", framework="fastapi", language_version=version, package_manager=pm,
                         build_command=install, evidence=evidence, confidence="medium",
                         notes=["FastAPI is a dependency but no `app = FastAPI()` was found in the usual entry files"])
    if "flask" in deps:
        found = _find_app(repo, "Flask")
        if found:
            evidence.append(found[0].replace(".", "/") + ".py")
            return Detection(runtime="python", framework="flask", language_version=version, package_manager=pm,
                             build_command=install, evidence=evidence,
                             start_command=f"gunicorn {found[0]}:{found[1]} --bind 0.0.0.0:{port}")
        if guess := _guess_app(repo):
            return Detection(runtime="python", framework="flask", language_version=version, package_manager=pm,
                             build_command=install, evidence=evidence + [guess.replace(".", "/") + ".py"],
                             start_command=f"gunicorn {guess}:app --bind 0.0.0.0:{port}", confidence="medium",
                             notes=[f"Assumed the app object is `app` in {guess.replace('.', '/')}.py; check the start command"])
        return Detection(runtime="python", framework="flask", language_version=version, package_manager=pm,
                         build_command=install, evidence=evidence, confidence="medium",
                         notes=["Flask is a dependency but no `app = Flask(...)` was found in the usual entry files"])
    entry = next((f for f in ("main.py", "app.py", "server.py") if repo.exists(f)), None)
    return Detection(runtime="python", language_version=version, package_manager=pm, build_command=install,
                     start_command=f"python {entry}" if entry else "", evidence=evidence + ([entry] if entry else []),
                     confidence="medium" if entry else "low", http=False,
                     notes=["No web framework found; make sure the app listens on 0.0.0.0:$PORT"]
                     + ([] if entry else ["No entry file found; enter a start command"]))


# ---- Go ----------------------------------------------------------------------------------------
def detect_go(repo: RepoView) -> Detection | None:
    mod = repo.read_text("go.mod")
    if mod is None and not repo.exists("go.mod"):
        return None
    mod = mod or ""
    m = re.search(r"^go\s+(\d+\.\d+)", mod, re.MULTILINE)
    version = m.group(1) if m else None
    evidence = ["go.mod", *_present(repo, "go.sum")]
    mains = sorted({p.rsplit("/", 1)[0] if "/" in p else "." for p in repo.paths()
                    if p.endswith("main.go") and (p == "main.go" or p.startswith("cmd/"))})
    pkg = "." if "." in mains else (f"./{mains[0]}" if mains else ".")
    notes = []
    if len(mains) > 1:
        notes.append(f"Several main packages found ({', '.join(mains)}); building {pkg}")
    if not mains:
        notes.append("No main.go found at the root or under cmd/; check the build command")
    return Detection(runtime="go", language_version=version, package_manager="go modules",
                     build_command=f"go build -o /app/server {pkg}", start_command="/app/server",
                     evidence=evidence + ([f"{pkg.lstrip('./') or '.'}/main.go".replace("./", "")] if mains else []),
                     notes=notes, confidence="high" if mains else "medium")


# ---- Rust ------------------------------------------------------------------------------------
def detect_rust(repo: RepoView) -> Detection | None:
    raw = repo.read_text("Cargo.toml")
    if raw is None and not repo.exists("Cargo.toml"):
        return None
    try:
        data = tomllib.loads(raw or "")
    except tomllib.TOMLDecodeError:
        return Detection(runtime="rust", confidence="low", evidence=["Cargo.toml"], notes=["Cargo.toml could not be parsed"])
    evidence = ["Cargo.toml", *_present(repo, "Cargo.lock", "rust-toolchain.toml")]
    bins = [b.get("name") for b in data.get("bin", []) if b.get("name")]
    name = bins[0] if bins else data.get("package", {}).get("name")
    if not name:
        members = data.get("workspace", {}).get("members", [])
        return Detection(runtime="rust", package_manager="cargo", evidence=evidence, confidence="low", supported=True,
                         notes=[f"Cargo workspace ({', '.join(members) or 'no members'}); choose a member package"],
                         build_command="cargo build --release", start_command="")
    return Detection(runtime="rust", package_manager="cargo", build_command="cargo build --release",
                     start_command=f"/app/{name}", evidence=evidence,
                     notes=[f"Runs the `{name}` binary; it must listen on 0.0.0.0:$PORT"])


# ---- Java ------------------------------------------------------------------------------------
def _xml_tag(text: str, tag: str) -> str | None:
    # first top-level occurrence outside <parent> / <dependencies>
    body = re.sub(r"<parent>.*?</parent>|<dependencies>.*?</dependencies>|<build>.*?</build>", "", text, flags=re.S)
    m = re.search(rf"<{tag}>\s*([^<\s]+)\s*</{tag}>", body)
    return m.group(1) if m else None


def detect_java(repo: RepoView) -> Detection | None:
    pom = repo.read_text("pom.xml")
    gradle = repo.read_text("build.gradle") or repo.read_text("build.gradle.kts")
    if pom is None and gradle is None and not _present(repo, "pom.xml", "build.gradle", "build.gradle.kts"):
        return None
    spring = "spring-boot" in (pom or "") + (gradle or "")
    port_flag = "-Dserver.port=$PORT " if spring else ""
    if pom is not None or repo.exists("pom.xml"):
        pom = pom or ""
        artifact, version = _xml_tag(pom, "artifactId"), _xml_tag(pom, "version")
        final = re.search(r"<finalName>\s*([^<\s]+)\s*</finalName>", pom)
        jar = f"target/{final.group(1)}.jar" if final else (f"target/{artifact}-{version}.jar" if artifact and version else "")
        wrapper = repo.exists("mvnw")
        jv = _xml_tag(pom, "java.version") or _xml_tag(pom, "maven.compiler.release")
        return Detection(runtime="java", framework="spring-boot" if spring else None, language_version=jv,
                         package_manager="maven", evidence=["pom.xml"] + (["mvnw"] if wrapper else []),
                         build_command=f"{'./mvnw' if wrapper else 'mvn'} -B -DskipTests package",
                         start_command=f"java {port_flag}-jar {jar}" if jar else "",
                         confidence="high" if jar else "medium",
                         notes=[] if jar else ["Could not work out the jar name from pom.xml; enter the start command"])
    gradle = gradle or ""
    settings = repo.read_text("settings.gradle") or repo.read_text("settings.gradle.kts") or ""
    m = re.search(r"rootProject\.name\s*=\s*['\"]([^'\"]+)['\"]", settings)
    v = re.search(r"^version\s*=\s*['\"]([^'\"]+)['\"]", gradle, re.MULTILINE)
    jar = f"build/libs/{m.group(1)}-{v.group(1)}.jar" if m and v else ""
    wrapper = repo.exists("gradlew")
    jv = re.search(r"JavaLanguageVersion\.of\((\d+)\)", gradle)
    return Detection(runtime="java", framework="spring-boot" if spring else None,
                     language_version=jv.group(1) if jv else None, package_manager="gradle",
                     evidence=_present(repo, "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "gradlew"),
                     build_command=f"{'./gradlew' if wrapper else 'gradle'} build -x test --no-daemon",
                     start_command=f"java {port_flag}-jar {jar}" if jar else "",
                     confidence="high" if jar else "medium",
                     notes=[] if jar else ["Could not work out the jar name; set rootProject.name and version or enter the start command"])


# ---- Detected but not built natively ----------------------------------------------------------
def detect_other(repo: RepoView) -> Detection | None:
    for runtime, manifest in (("ruby", "Gemfile"), ("php", "composer.json"), ("elixir", "mix.exs"), ("dotnet", "global.json")):
        if repo.exists(manifest):
            return Detection(runtime=runtime, supported=False, confidence="medium", evidence=[manifest],
                             notes=[f"{runtime.title()} is detected but Rover cannot build it natively yet; add a Dockerfile"])
    return None


def detect_html(repo: RepoView) -> Detection | None:
    """Plain HTML with no package.json: a Node.js web service serving the folder (no static hosting)."""
    if repo.exists("index.html"):
        return Detection(runtime="node", framework="html", start_command=spa_start_command("."), publish_directory=".",
                         evidence=["index.html"], http=True,
                         notes=["Served by Rover's Node.js production server (no build step)"])
    return None


Detector = Callable[[RepoView], Detection | None]
# Priority: an explicit Dockerfile wins, then language manifests, then a plain HTML folder.
DETECTORS: list[Detector] = [detect_docker, detect_node, detect_python, detect_go, detect_rust, detect_java,
                             detect_other, detect_html]


def _detect_node_or_html(repo: RepoView) -> Detection | None:
    return detect_node(repo) or detect_html(repo)


BY_RUNTIME: dict[str, Detector] = {"docker": detect_docker, "node": _detect_node_or_html, "python": detect_python,
                                   "go": detect_go, "rust": detect_rust, "java": detect_java}


def _first_line_value(text: str, key: str) -> str:
    m = re.search(rf"^\s*-?\s*{key}\s*:\s*(.+?)\s*$", text, re.MULTILINE)
    return m.group(1).strip().strip("'\"") if m else ""


def platform_commands(repo: RepoView) -> tuple[str, str, list[str]]:
    """Build and start commands the repository already declares for another host (Railway, Render, Heroku):
    (build, start, files they came from). The author wrote and tested these, so they beat a guess."""
    build = start = ""
    sources: list[str] = []
    text = repo.read_text("railway.toml")
    if text:
        try:
            cfg = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            cfg = {}
        b, s = (cfg.get("build") or {}).get("buildCommand"), (cfg.get("deploy") or {}).get("startCommand")
        if isinstance(b, str) or isinstance(s, str):
            build, start = (b if isinstance(b, str) else ""), (s if isinstance(s, str) else "")
            sources.append("railway.toml")
    text = repo.read_text("railway.json")
    if text and not (build and start):
        try:
            cfg = json.loads(text)
        except json.JSONDecodeError:
            cfg = {}
        if isinstance(cfg, dict):
            b, s = (cfg.get("build") or {}).get("buildCommand"), (cfg.get("deploy") or {}).get("startCommand")
            if (isinstance(b, str) and not build) or (isinstance(s, str) and not start):
                build = build or (b if isinstance(b, str) else "")
                start = start or (s if isinstance(s, str) else "")
                sources.append("railway.json")
    text = repo.read_text("render.yaml")
    if text and not (build and start):
        b, s = _first_line_value(text, "buildCommand"), _first_line_value(text, "startCommand")
        if (b and not build) or (s and not start):
            build, start = build or b, start or s
            sources.append("render.yaml")
    text = repo.read_text("Procfile")
    if text and not start:
        procs = dict(re.findall(r"^(\w+)\s*:\s*(.+?)\s*$", text, re.MULTILINE))
        if procs.get("web"):
            start = f"{procs['release']} && {procs['web']}" if procs.get("release") else procs["web"]
            sources.append("Procfile")
    return build.strip(), start.strip(), sources


def _with_platform_commands(repo: RepoView, result: Detection | None) -> Detection | None:
    if result is None or result.runtime == "docker" or not result.supported:
        return result
    build, start, sources = platform_commands(repo)
    if not sources:
        return result
    if build:
        result.build_command = build
    if start:
        result.start_command = start
    result.evidence = [*result.evidence, *sources]
    result.notes = [*result.notes, f"Build and start commands taken from {', '.join(sources)}"]
    return result


def detect(repo: RepoView) -> Detection | None:
    for detector in DETECTORS:
        result = detector(repo)
        if result is not None:
            return _with_platform_commands(repo, result)
    return None


def detect_for_runtime(repo: RepoView, runtime: str) -> Detection | None:
    """Suggestions for a runtime the user picked; None when that runtime's files are missing."""
    fn = BY_RUNTIME.get(runtime)
    return _with_platform_commands(repo, fn(repo)) if fn else None


# pnpm major that writes each lockfileVersion (the newest pnpm can refuse older lockfiles/settings).
_PNPM_FOR_LOCKFILE = {"9": "10", "6": "8", "5": "7"}


def pinned_package_manager(repo: RepoView) -> str | None:
    """Package manager to install for a Node build when package.json does not pin one ("packageManager").

    Without a pin, corepack downloads the newest release on every build, which is slow and can reject a
    lockfile written by an older major (e.g. pnpm 12 ignoring package.json "pnpm.overrides").
    """
    try:
        pkg = json.loads(repo.read_text("package.json") or "{}")
    except json.JSONDecodeError:
        pkg = {}
    if str(pkg.get("packageManager") or ""):
        return None  # corepack honours the project's own pin
    lock = repo.read_text("pnpm-lock.yaml")
    if lock is not None:
        m = re.search(r"lockfileVersion:\s*['\"]?(\d+)", lock)
        return "pnpm@" + _PNPM_FOR_LOCKFILE.get(m.group(1) if m else "9", "10")
    if repo.exists("yarn.lock") and not repo.exists(".yarnrc.yml"):
        return "yarn@1"
    return None


_INSTALL_STEP_RE = re.compile(
    r"(^|&&|;|\|\|)\s*(npm\s+(ci|install|i)\b|pnpm\s+(install|i)\b|yarn\s*($|&&|;|\|\||install\b|--)|bun\s+(install|i)\b)")


def has_node_install(command: str) -> bool:
    """True when a Node build command installs dependencies itself (npm ci, pnpm install, yarn, bun install, ...)."""
    return bool(_INSTALL_STEP_RE.search(command or ""))



def node_install_command(repo: RepoView, pm_hint: str | None = None) -> tuple[str, str, str | None]:
    """(package manager, deterministic install command, lockfile or None) for the Node project in ``repo``,
    from its lockfile / packageManager field. Never mixes package managers."""
    try:
        pkg = json.loads(repo.read_text("package.json") or "{}")
    except json.JSONDecodeError:
        pkg = {}
    pm, evidence = _node_pm(repo, pkg)
    if pm_hint and not evidence:
        pm = pm_hint
    lock = next((e for e in evidence if not e.startswith("package.json")), None)
    return pm, _node_install(pm, repo, pkg), lock


def find_js_workspace_root(top: str, folder: str) -> str | None:
    """The nearest folder above ``folder`` (and not above ``top``) that is a JS workspace root
    (pnpm-workspace.yaml, or package.json with "workspaces"), or None."""
    top, cur = os.path.normpath(top), os.path.normpath(folder)
    while cur != top and cur.startswith(top):
        cur = os.path.dirname(cur)
        if os.path.isfile(os.path.join(cur, "pnpm-workspace.yaml")):
            return cur
        try:
            with open(os.path.join(cur, "package.json"), encoding="utf-8") as fh:
                if json.load(fh).get("workspaces"):
                    return cur
        except (OSError, ValueError, AttributeError):
            pass
    return None


# First word of a build script -> the package that provides that command.
BUILD_CLIS = {"next": "next", "vite": "vite", "nuxt": "nuxt", "nuxi": "nuxt", "astro": "astro", "remix": "@remix-run/dev",
              "nest": "@nestjs/cli", "tsc": "typescript", "react-scripts": "react-scripts", "ng": "@angular/cli",
              "svelte-kit": "@sveltejs/kit", "vue-cli-service": "@vue/cli-service", "parcel": "parcel",
              "webpack": "webpack", "tsup": "tsup", "turbo": "turbo"}


def missing_build_cli(pkg: dict, *workspace_pkgs: dict) -> tuple[str, str] | None:
    """(command, package) when the build script calls a known CLI whose package is declared nowhere
    (neither this package.json nor the workspace root's): installing can never provide it."""
    script = str((pkg.get("scripts") or {}).get("build") or "")
    m = re.match(r"\s*([A-Za-z@][\w@/.-]*)", script)
    if not m or m.group(1) not in BUILD_CLIS:
        return None
    package = BUILD_CLIS[m.group(1)]
    for p in (pkg, *workspace_pkgs):
        if package in {**(p.get("dependencies") or {}), **(p.get("devDependencies") or {})}:
            return None
    return m.group(1), package


_NOT_FOUND_RE = re.compile(r"sh: \d+: ([\w@/.-]+): not found")


def explain_command_not_found(log_tail: str, *, installed: bool, pkg: dict, workspace_pkgs: tuple[dict, ...] = ()) -> str | None:
    """Turn `sh: 1: next: not found` (exit 127) into the actual reason."""
    m = _NOT_FOUND_RE.search(log_tail or "")
    if not m:
        return None
    cmd = m.group(1)
    package = BUILD_CLIS.get(cmd, cmd)
    declared = any(package in {**(p.get("dependencies") or {}), **(p.get("devDependencies") or {})}
                   for p in (pkg, *workspace_pkgs))
    if not declared:
        return (f"`{cmd}` is not installed because package.json does not declare `{package}`. Add it "
                f"(e.g. npm install {package}), commit the updated lockfile and redeploy.")
    if not installed:
        return (f"`{cmd}` was not found because dependencies were never installed: the build command has no install "
                "step. Use e.g. `npm ci && npm run build`, or leave the build command empty to use the detected one.")
    return (f"`{package}` is declared but `{cmd}` was not found after installing. Check the Root directory (it must be "
            "the folder with this package.json) and that the lockfile matches package.json.")


def node_install_step(build_command: str, install: str) -> str | None:
    """The install to run before ``build_command``, or None when the build command installs dependencies itself
    (customer commands are run unchanged)."""
    return None if has_node_install(build_command) else install


# ---- Python web apps: bundled front-end, Django static files and host settings ---------------------
# Folders where a Python web app usually keeps its JavaScript front-end (React/Vite/Tailwind ...).
PY_FRONTEND_DIRS = ("frontend", "client", "web", "ui", "static_src", "assets", ".")
_JS_TOOL_RE = re.compile(r"(^|&&|;|\|\|)\s*(npm|npx|pnpm|yarn|bun|bunx)\s")


@dataclass
class PythonWebPlan:
    """What a Python web build needs besides installing its Python dependencies."""
    frontend_dir: str = ""        # repository folder whose package.json "build" script Rover runs first
    frontend_install: str = ""
    frontend_build: str = ""
    post_build: str = ""          # e.g. Django collectstatic, after the build command
    warnings: list[str] = field(default_factory=list)
    django: bool = False
    missing_env: list[str] = field(default_factory=list)  # settings stop the app at start without these


# Set by Rover on every container, so settings may require them.
RUNTIME_PROVIDED_ENV = frozenset({"PORT", "ROVER_EXTERNAL_HOSTNAME", "ROVER_EXTERNAL_URL", "ROVER_SERVICE",
                                  "ROVER_DEPLOYMENT_ID"})
# os.environ["X"] raises KeyError; django-environ's env("X") / env.str("X") and python-decouple's config("X")
# raise when there is no default. Only plain module-level statements count: an indented one may sit in a
# branch or a try block, and a line with `if`/`else`/`or` has its own fallback.
_REQUIRED_ENV_RES = (
    re.compile(r"\bos\.environ\[\s*['\"](\w+)['\"]\s*\]"),
    re.compile(r"(?<![\w.])(?:env(?:\.\w+)?|config)\(\s*['\"](\w+)['\"]\s*(?:,\s*cast\s*=\s*\w+\s*)?\)"),
)
# NAME = os.getenv("X") / os.environ.get("X") followed by `if not NAME: raise ...`
_ASSIGNED_ENV_RE = re.compile(
    r"^(\w+)\s*=\s*os\.(?:getenv|environ\.get)\(\s*['\"](\w+)['\"]\s*(?:,\s*(?:None|''|\"\")\s*)?\)\s*$", re.MULTILINE)


def required_env(settings: str) -> list[str]:
    """Environment variables a Django settings module cannot start without (no default given)."""
    names: list[str] = []
    for line in settings.splitlines():
        code = line.split("#", 1)[0]
        if not code[:1].isalpha() or re.search(r"\b(if|else|or|try|except)\b", code):
            continue
        for rx in _REQUIRED_ENV_RES:
            names += rx.findall(code)
    for m in _ASSIGNED_ENV_RE.finditer(settings):
        var, env_name = m.group(1), m.group(2)
        after = settings[m.end():m.end() + 400]
        if re.search(rf"^if\s+not\s+{var}\s*:\s*\n?\s*raise\b", after, re.MULTILINE):
            names.append(env_name)
    return list(dict.fromkeys(names))


def _read(root: str, rel: str) -> str:
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _django_settings_text(root: str) -> str:
    """Source of the settings module manage.py points at (a settings.py or a settings/ package)."""
    m = re.search(r"DJANGO_SETTINGS_MODULE['\"]\s*,\s*['\"]([\w.]+)['\"]", _read(root, "manage.py"))
    if not m:
        return ""
    rel = m.group(1).replace(".", "/")
    if os.path.isfile(os.path.join(root, rel + ".py")):
        return _read(root, rel + ".py")
    pkg = os.path.join(root, rel)
    if os.path.isdir(pkg):
        return "\n".join(_read(pkg, f) for f in sorted(os.listdir(pkg)) if f.endswith(".py"))
    return ""


def _setting_expr(text: str, name: str) -> str:
    """Every statement that assigns or extends ``name``, joined (brackets balanced across lines)."""
    out = []
    for m in re.finditer(rf"^[ \t]*{name}\s*(=|\+=|\.append|\.extend|\.insert)", text, re.MULTILINE):
        depth, i = 0, m.start()
        while i < len(text):
            ch = text[i]
            depth += ch in "([{"
            depth -= ch in ")]}"
            if ch == "\n" and depth <= 0:
                break
            i += 1
        out.append(text[m.start():i])
    return "\n".join(out)


def _env_names(expr: str) -> list[str]:
    return re.findall(r"(?:getenv|environ\.get|environ\[|env(?:\.\w+)?)\(?\s*['\"](\w+)['\"]", expr)


def _host_allowed(expr: str, host: str) -> bool:
    for lit in re.findall(r"['\"]([^'\"]+)['\"]", expr):
        lit = lit.strip().lower()
        if lit == "*" or lit == host or (lit.startswith(".") and (host.endswith(lit) or host == lit[1:])):
            return True
    return False


def python_web_plan(root: str, build_command: str, env: dict[str, str], hostnames: list[str]) -> PythonWebPlan:
    """Inspect a Python app's checkout (read only) for a JavaScript front-end to build, Django static files
    to collect, and Django settings that would reject Rover's hostname or lose data."""
    plan = PythonWebPlan()
    if not _JS_TOOL_RE.search(" " + (build_command or "")):
        for folder in PY_FRONTEND_DIRS:
            try:
                pkg = json.loads(_read(root, os.path.join(folder, "package.json")) or "null")
            except json.JSONDecodeError:
                continue
            if isinstance(pkg, dict) and isinstance(pkg.get("scripts"), dict) and pkg["scripts"].get("build"):
                pm, install, _lock = node_install_command(DirectoryRepo(os.path.join(root, folder)))
                plan.frontend_dir, plan.frontend_install = folder, install
                plan.frontend_build = {"yarn": "yarn build", "bun": "bun run build"}.get(pm, f"{pm} run build")
                break
    if not os.path.isfile(os.path.join(root, "manage.py")):
        return plan
    settings = _django_settings_text(root)
    if not settings:
        return plan
    plan.django = True
    plan.missing_env = [n for n in required_env(settings) if not env.get(n) and n not in RUNTIME_PROVIDED_ENV]
    if re.search(r"^STATIC_ROOT\s*=", settings, re.MULTILINE) and "collectstatic" not in (build_command or ""):
        plan.post_build = "python manage.py collectstatic --noinput"
    hosts = [h.lower() for h in hostnames if h]
    allowed = _setting_expr(settings, "ALLOWED_HOSTS")
    if allowed and hosts:
        names = _env_names(allowed)
        if names:
            if not any(env.get(n) for n in names) and not all(_host_allowed(allowed, h) for h in hosts):
                plan.warnings.append(
                    f"Django reads ALLOWED_HOSTS from {', '.join(dict.fromkeys(names))}, which is not set: add "
                    f"{names[0]}={','.join(hosts)} under Environment, or Django answers 400 Bad Request.")
        elif not all(_host_allowed(allowed, h) for h in hosts):
            missing = [h for h in hosts if not _host_allowed(allowed, h)]
            plan.warnings.append(
                f"settings.py lists ALLOWED_HOSTS without {', '.join(missing)}, so Django answers 400 Bad Request on "
                f"this service's address. Read it from the environment, e.g. ALLOWED_HOSTS = "
                f"os.getenv('ALLOWED_HOSTS', 'localhost').split(','), and set ALLOWED_HOSTS={','.join(hosts)} "
                f"(Rover also gives every service ROVER_EXTERNAL_HOSTNAME).")
    csrf = _setting_expr(settings, "CSRF_TRUSTED_ORIGINS")
    if csrf and hosts:
        names = _env_names(csrf) + re.findall(r"getenv\(\s*['\"](\w*CSRF\w*)['\"]", settings)
        origins = [f"https://{h}" for h in hosts]
        if not any(env.get(n) for n in names) and not any(o in csrf for o in origins):
            fix = (f"set {names[0]}={','.join(origins)} under Environment" if names
                   else f"add {', '.join(origins)} to CSRF_TRUSTED_ORIGINS (or read it from the environment)")
            plan.warnings.append(f"CSRF_TRUSTED_ORIGINS does not include this service's address: {fix}, "
                                 "or logins and form posts fail with 403.")
    uses_sqlite = "sqlite3" in settings
    reads_url = "DATABASE_URL" in settings or "dj_database_url" in settings
    if uses_sqlite and not env.get("DATABASE_URL"):
        plan.warnings.append(
            "The database is a SQLite file inside the container. Rover runs apps on a read-only filesystem "
            "(and every deploy starts from a fresh image), so saving data fails. "
            + ("Set DATABASE_URL to a PostgreSQL database under Environment." if reads_url else
               "Read the database from DATABASE_URL (e.g. dj_database_url.config()) and point it at PostgreSQL."))
    return plan


# ---- faster Node installs ------------------------------------------------------------------------
# Files a dependency install reads. Only root-level files; anything else the install might need
# (patches, Yarn Berry's .yarn folder, lifecycle scripts reading the source) turns the layering off.
_INSTALL_INPUTS = ("package.json", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock",
                   "bun.lock", "bun.lockb", ".npmrc", ".yarnrc", ".pnpmfile.cjs")
_INSTALL_SCRIPTS = ("preinstall", "install", "postinstall", "prepare", "prepublish", "dependencies")


def install_layer_files(root: str) -> tuple[str, ...]:
    """The files to copy before ``npm ci`` & co. so their layer survives code-only changes, or () when the
    install may read more of the repository than these (then everything is copied first, as before)."""
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as fh:
            pkg = json.load(fh)
    except (OSError, ValueError):
        return ()
    if not isinstance(pkg, dict) or pkg.get("workspaces"):
        return ()
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    if any(scripts.get(k) for k in _INSTALL_SCRIPTS):
        return ()
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        deps = pkg.get(section) if isinstance(pkg.get(section), dict) else {}
        if any(str(v).startswith(("file:", "link:", "portal:", "workspace:")) for v in deps.values()):
            return ()
    if any(os.path.exists(os.path.join(root, p)) for p in
           ("pnpm-workspace.yaml", ".yarnrc.yml", ".yarn", "patches", ".pnpm-patches")):
        return ()
    return tuple(f for f in _INSTALL_INPUTS if os.path.isfile(os.path.join(root, f)))


def fast_install(cmd: str) -> str:
    """Rover's own install step, reading packages from the build cache first and skipping the audit and
    funding requests (they only print advice). Lockfile checks stay as strict as before."""
    if re.fullmatch(r"npm (ci|install)", cmd):
        return f"{cmd} --prefer-offline --no-audit --no-fund"
    if cmd.startswith("pnpm install") or cmd == "yarn install --frozen-lockfile":
        return f"{cmd} --prefer-offline"
    return cmd
