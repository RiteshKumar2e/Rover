"""Fixture tests for build-configuration detection, monorepo inspection and override resolution."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rover_engine.builders.dockerfile_gen import BuildSpec, BuildSpecError, render_dockerfile  # noqa: E402
from rover_engine.runtimes.detect import DictRepo, DirectoryRepo, detect, detect_for_runtime  # noqa: E402
from rover_engine.runtimes.inspect import files_to_read, inspect  # noqa: E402
from rover_engine.runtimes.resolve import resolve  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def pkg(deps=None, scripts=None, **extra):
    return json.dumps({"name": "x", "dependencies": deps or {}, "scripts": scripts or {}, **extra})


# ---- package managers ------------------------------------------------------------------------
@pytest.mark.parametrize("lock,install,run_build,start", [
    ("package-lock.json", "npm ci", "npm run build", "npm start"),
    ("pnpm-lock.yaml", "pnpm install --frozen-lockfile", "pnpm run build", "pnpm run start"),
    ("yarn.lock", "yarn install --frozen-lockfile", "yarn build", "yarn start"),
    ("bun.lock", "bun install --frozen-lockfile", "bun run build", "bun run start"),
])
def test_node_package_managers(lock, install, run_build, start):
    d = detect(DictRepo({"package.json": pkg({"express": "4"}, {"build": "tsc", "start": "node dist/index.js"}), lock: ""}))
    assert d.runtime == "node" and d.framework == "express"
    assert d.build_command == f"{install} && {run_build}"
    assert d.start_command == start
    assert lock in d.evidence and d.confidence == "high"


def test_yarn_berry_and_package_manager_field():
    d = detect(DictRepo({"package.json": pkg(scripts={"start": "node s.js"}), "yarn.lock": "", ".yarnrc.yml": ""}))
    assert d.build_command == "yarn install --immutable"
    d = detect(DictRepo({"package.json": pkg(scripts={"start": "node s.js"}, packageManager="pnpm@9.1.0")}))
    assert d.package_manager == "pnpm" and "package.json (packageManager)" in d.evidence


def test_node_missing_start_script_is_flagged():
    d = detect(DictRepo({"package.json": pkg({"lodash": "4"}, {"build": "tsc"})}))
    assert d.runtime == "node" and d.start_command == ""
    assert d.confidence == "medium" and any("start" in n for n in d.notes)


def test_node_entry_file_fallback():
    d = detect(DictRepo({"package.json": pkg(), "server.js": "require('http')"}))
    assert d.start_command == "node server.js"


# ---- python -------------------------------------------------------------------------------------
def test_python_uv_and_poetry():
    uv = detect(DictRepo({"pyproject.toml": '[project]\nname="a"\ndependencies=["fastapi"]', "uv.lock": "",
                          "main.py": "from fastapi import FastAPI\napi = FastAPI()\n"}))
    assert uv.package_manager == "uv" and "uv export" in uv.build_command
    assert uv.start_command.startswith("uvicorn main:api ")
    po = detect(DictRepo({"pyproject.toml": '[tool.poetry.dependencies]\nflask="3"', "poetry.lock": "",
                          "app.py": "from flask import Flask\napp = Flask(__name__)\n"}))
    assert po.package_manager == "poetry" and po.start_command.startswith("gunicorn app:app")


def test_python_plain_script_low_confidence():
    d = detect(DictRepo({"requirements.txt": "requests"}))
    assert d.runtime == "python" and d.start_command == "" and d.confidence == "low" and not d.http


# ---- compiled runtimes (real fixture folders) -----------------------------------------------
def test_go_fixture():
    d = detect(DirectoryRepo(FIX / "go"))
    assert (d.runtime, d.language_version) == ("go", "1.22")
    assert d.build_command == "go build -o /app/server ./cmd/api" and d.start_command == "/app/server"


def test_rust_fixture():
    d = detect(DirectoryRepo(FIX / "rust"))
    assert d.runtime == "rust" and d.start_command == "/app/demo" and d.build_command == "cargo build --release"


def test_rust_workspace_needs_member():
    d = detect(DictRepo({"Cargo.toml": '[workspace]\nmembers=["api","cli"]'}))
    assert d.confidence == "low" and d.start_command == "" and "api" in d.notes[0]


@pytest.mark.parametrize("name,tool,jar", [("java-maven", "maven", "target/demo-1.0.0.jar"),
                                           ("java-gradle", "gradle", "build/libs/demo-1.0.0.jar")])
def test_java_fixtures(name, tool, jar):
    d = detect(DirectoryRepo(FIX / name))
    assert d.runtime == "java" and d.package_manager == tool and d.language_version == "21"
    assert d.start_command == f"java -jar {jar}"


def test_spring_boot_gets_port_flag_and_wrapper():
    pom = "<project><artifactId>svc</artifactId><version>2.0</version><dependencies>spring-boot-starter-web</dependencies></project>"
    d = detect(DictRepo({"pom.xml": pom, "mvnw": ""}))
    assert d.framework == "spring-boot" and d.build_command.startswith("./mvnw ")
    assert d.start_command == "java -Dserver.port=$PORT -jar target/svc-2.0.jar"


# ---- docker / front-end builds / unsupported / empty ----------------------------------------------------
def test_docker_beats_manifests():
    d = detect(DictRepo({"Dockerfile": "FROM x\nEXPOSE 8000", "package.json": pkg(), "go.mod": "module x"}))
    assert d.runtime == "docker" and d.port == 8000


def test_vite_and_plain_html_run_as_node_web_services():
    v = detect(DictRepo({"package.json": pkg({"vite": "5"}, {"build": "vite build"}), "pnpm-lock.yaml": ""}))
    assert (v.runtime, v.publish_directory, v.build_command) == ("node", "dist", "pnpm install --frozen-lockfile && pnpm run build")
    assert v.start_command == "node .rover/spa-server.mjs dist" and v.http
    html = detect(DictRepo({"index.html": "<h1>"}))
    assert (html.runtime, html.framework, html.start_command) == ("node", "html", "node .rover/spa-server.mjs .")


def test_unsupported_runtime_is_honest():
    d = detect(DictRepo({"Gemfile": "gem 'rails'"}))
    assert d.runtime == "ruby" and d.supported is False and "Dockerfile" in d.notes[0]


def test_empty_repository():
    r = inspect(DictRepo({}))
    assert r.empty and r.candidates == [] and r.recommended is None


def test_no_recognisable_app():
    r = inspect(DictRepo({"README.md": "hi", "notes/todo.txt": ""}))
    assert not r.empty and r.candidates == [] and "Dockerfile" in r.notes[0]


# ---- monorepos -----------------------------------------------------------------------------------
def monorepo():
    return DictRepo({
        "package.json": pkg(workspaces=["apps/*", "packages/*"], scripts={"build": "turbo build"}),
        "pnpm-workspace.yaml": "packages:\n  - apps/*\n", "turbo.json": "{}",
        "apps/web/package.json": pkg({"next": "14"}, {"build": "next build", "start": "next start"}),
        "apps/api/package.json": pkg({"express": "4"}, {"start": "node index.js"}),
        "packages/ui/package.json": pkg({"react": "18"}),
        "services/worker/go.mod": "module w\n\ngo 1.22\n", "services/worker/main.go": "package main",
        "docs/index.html": "<h1>docs</h1>",
        "apps/web/node_modules/x/package.json": pkg(),
    })


def test_monorepo_candidates_and_ranking():
    r = inspect(monorepo())
    roots = [c.root for c in r.candidates]
    assert r.monorepo and r.workspace_tool == "pnpm"
    assert "docs" not in roots and not any("node_modules" in x for x in roots)
    assert set(roots) >= {"apps/web", "apps/api", "services/worker", "packages/ui"}
    assert r.recommended.root in {"apps/web", "apps/api"}  # not the workspace root, not a library
    assert roots.index("packages/ui") > roots.index("apps/api")
    assert roots[-1] == "" or roots.index("") > roots.index("apps/web")  # aggregator root ranks low
    go = next(c for c in r.candidates if c.root == "services/worker")
    assert go.detection.build_command == "go build -o /app/server ."
    web = next(c for c in r.candidates if c.root == "apps/web")
    # Lockfile is outside the member folder, so install is not frozen but uses the workspace's manager.
    assert web.detection.build_command == "pnpm install && pnpm run build" and web.detection.package_manager == "pnpm"


def test_workspace_dependency_is_explained_and_supported():
    repo = DictRepo({"pnpm-workspace.yaml": "", "package.json": pkg(),
                     "apps/web/package.json": pkg({"@acme/ui": "workspace:*", "express": "4"}, {"start": "node s.js"})})
    web = next(c for c in inspect(repo).candidates if c.root == "apps/web")
    note = web.detection.notes[-1]
    # Built from the workspace root now (pipeline), so no longer a reason to lower confidence.
    assert web.detection.confidence == "high" and "@acme/ui" in note and "workspace root" in note


def test_files_to_read_is_bounded_and_skips_ignored():
    paths = monorepo().paths()
    wanted = files_to_read(paths)
    assert "apps/web/package.json" in wanted and "pnpm-workspace.yaml" in wanted
    assert not any("node_modules" in p for p in wanted)


def test_detect_for_runtime_and_invalid_override():
    repo = DictRepo({"package.json": pkg({"vite": "5"}, {"build": "vite build"})})
    assert detect_for_runtime(repo, "node").publish_directory == "dist"
    assert detect_for_runtime(repo, "static") is None  # no static-site runtime
    assert detect_for_runtime(repo, "go") is None  # invalid override: no go.mod


# ---- override resolution --------------------------------------------------------------------------
SAVED = {"runtime": "node", "build_command": "npm ci", "start_command": "npm start", "publish_directory": ""}
PREV = {"runtime": "node", "build_command": "npm ci", "start_command": "npm start", "publish_directory": ""}
NEW = {"runtime": "node", "build_command": "pnpm install --frozen-lockfile", "start_command": "pnpm run start",
       "publish_directory": "", "supported": True}


def test_resolve_follows_suggestion_when_not_overridden():
    r = resolve(SAVED, [], PREV, NEW)
    assert r.config["build_command"] == NEW["build_command"] and r.config["start_command"] == "pnpm run start"
    assert ("build_command", "npm ci", NEW["build_command"]) in r.changed


def test_resolve_never_touches_overrides():
    r = resolve({**SAVED, "start_command": "node custom.js"}, ["start_command"], PREV, NEW)
    assert r.config["start_command"] == "node custom.js" and r.kept_overrides == ["start_command"]
    empty = resolve({**SAVED, "build_command": ""}, ["build_command"], PREV, NEW)
    assert empty.config["build_command"] == ""  # an empty override means "no build step"


def test_resolve_keeps_legacy_user_values():
    # Saved before overrides were tracked: differs from the previous suggestion, so it was typed by a user.
    r = resolve({**SAVED, "start_command": "node legacy.js"}, [], None, NEW)
    assert r.config["start_command"] == "node legacy.js"
    filled = resolve({**SAVED, "start_command": ""}, [], None, NEW)
    assert filled.config["start_command"] == "pnpm run start"


def test_resolve_runtime_auto_and_pinned():
    auto = resolve({"runtime": "auto", "build_command": "", "start_command": ""}, [], None, NEW)
    assert auto.config["runtime"] == "node" and auto.changed == []
    pinned = resolve({**SAVED, "runtime": "docker"}, ["runtime"], PREV, NEW)
    assert pinned.config["runtime"] == "docker" and pinned.config["build_command"] == "npm ci"
    # Created while inspection was down: the form sent "auto" marked as edited. Auto still takes detection.
    marked = resolve({"runtime": "auto", "build_command": "npm run build", "start_command": ""},
                     ["runtime", "build_command"], None, NEW)
    assert marked.config["runtime"] == "node" and marked.config["build_command"] == "npm run build"


# ---- generated Dockerfiles for the new runtimes ----------------------------------------------------
def test_compiled_runtimes_render_two_stage_non_root():
    for runtime, start in (("go", "/app/server"), ("rust", "/app/demo"), ("java", "java -jar target/a.jar")):
        text = render_dockerfile(BuildSpec(runtime=runtime, build_command="make", start_command=start))
        assert text.count("FROM ") == 2 and "USER rover" in text and "--mount=type=secret,id=rover_env" in text
    with pytest.raises(BuildSpecError):
        render_dockerfile(BuildSpec(runtime="go", build_command="go build ."))  # no start command


def test_java_build_failure_is_not_masked():
    text = render_dockerfile(BuildSpec(runtime="java", build_command="mvn package", start_command="java -jar x.jar"))
    run = next(line for line in text.splitlines() if "mvn package" in line)
    assert "mvn package && (" in run and "; true" not in run


def test_pipenv_without_lockfile_does_not_use_deploy():
    """Audit F14: `pipenv install --deploy` aborts when Pipfile.lock is missing."""
    from rover_engine.runtimes.detect import DictRepo, detect

    no_lock = detect(DictRepo({"Pipfile": "[packages]\nflask='*'\n", "app.py": "from flask import Flask\napp=Flask(__name__)"}))
    assert "--skip-lock" in no_lock.build_command and "--deploy" not in no_lock.build_command
    locked = detect(DictRepo({"Pipfile": "[packages]\nflask='*'\n", "Pipfile.lock": "{}",
                              "app.py": "from flask import Flask\napp=Flask(__name__)"}))
    assert "--deploy" in locked.build_command



def test_node_install_step_runs_before_a_build_command_without_one():
    """`npm run build` alone failed with `next: not found`: nothing ever installed node_modules."""
    from rover_engine.runtimes.detect import has_node_install, node_install_step

    assert node_install_step("npm run build", "npm ci") == "npm ci"
    assert node_install_step("", "pnpm install --frozen-lockfile") == "pnpm install --frozen-lockfile"
    for already in ("npm ci && npm run build", "npm install", "npm i && vite build", "yarn && yarn build",
                    "yarn install --immutable && yarn build", "pnpm i && pnpm build", "bun install && bun run build"):
        assert has_node_install(already) and node_install_step(already, "npm ci") is None  # customer command kept
    assert not has_node_install("npm run install-hooks && npm run build")  # a script name is not an install
    assert not has_node_install("npm run build") and not has_node_install("yarn build")


def test_node_dockerfile_installs_in_its_own_step_with_dev_dependencies():
    df = render_dockerfile(BuildSpec(runtime="node", build_command="npm run build", start_command="npm start",
                                     install_command="npm ci", cache_key="org1"))
    lines = df.splitlines()
    install = next(i for i, ln in enumerate(lines) if "npm ci" in ln)
    build = next(i for i, ln in enumerate(lines) if "npm run build" in ln)
    assert install < build < next(i for i, ln in enumerate(lines) if ln == "ENV NODE_ENV=production")
    assert "unset NODE_ENV" in lines[install]  # a customer NODE_ENV=production must not drop devDependencies
    assert "unset NODE_ENV" not in lines[build]  # the customer's build still sees their variables


def test_next_build_keeps_its_compiler_cache_between_builds_of_one_service():
    df = render_dockerfile(BuildSpec(runtime="node", build_command="npm run build", start_command="npm start",
                                     install_command="npm ci", cache_key="org1", next_cache_key="svc1-"))
    build = next(ln for ln in df.splitlines() if "npm run build" in ln)
    assert "--mount=type=cache,id=rover-next-svc1-,target=/app/.next/cache,uid=10001,gid=10001" in build
    # .next exists (owned by the app user) before the mount, or BuildKit would create it as root.
    assert df.index("RUN mkdir -p /app/.next") < df.index(build)
    install = next(ln for ln in df.splitlines() if "npm ci" in ln)
    assert ".next/cache" not in install
    member = render_dockerfile(BuildSpec(runtime="node", build_command="pnpm run build", app_dir="apps/web",
                                         next_cache_key="svc1-apps-web"))
    assert "target=/app/apps/web/.next/cache" in member
    plain = render_dockerfile(BuildSpec(runtime="node", build_command="npm run build"))
    assert ".next/cache" not in plain


def test_monorepo_member_builds_from_the_workspace_root(tmp_path):
    import json

    from rover_engine.runtimes.detect import DirectoryRepo, find_js_workspace_root, node_install_command

    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "pnpm-workspace.yaml").write_text("packages: ['apps/*', 'packages/*']\n")
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    (tmp_path / "package.json").write_text(json.dumps({"private": True}))
    (tmp_path / "apps" / "web" / "package.json").write_text(json.dumps({"dependencies": {"next": "15"}}))
    root = find_js_workspace_root(str(tmp_path), str(tmp_path / "apps" / "web"))
    assert root == str(tmp_path)
    assert node_install_command(DirectoryRepo(root)) == ("pnpm", "pnpm install --frozen-lockfile", "pnpm-lock.yaml")
    assert find_js_workspace_root(str(tmp_path), str(tmp_path)) is None  # the root itself is not a member
    df = render_dockerfile(BuildSpec(runtime="node", build_command="pnpm run build", start_command="pnpm start",
                                     install_command="pnpm install --frozen-lockfile", app_dir="apps/web"))
    lines = df.splitlines()
    assert lines.index("WORKDIR /app/apps/web") > next(i for i, ln in enumerate(lines) if "pnpm install" in ln)


def test_missing_framework_dependency_is_reported_not_installed():
    from rover_engine.runtimes.detect import explain_command_not_found, missing_build_cli

    pkg = {"scripts": {"build": "next build"}, "dependencies": {"react": "19"}}
    assert missing_build_cli(pkg) == ("next", "next")
    assert missing_build_cli(pkg, {"devDependencies": {"next": "15"}}) is None  # declared at the workspace root
    assert missing_build_cli({"scripts": {"build": "node build.js"}}) is None
    log = "#13 2.045 sh: 1: next: not found"
    assert "does not declare `next`" in explain_command_not_found(log, installed=True, pkg=pkg)
    ok_pkg = {"dependencies": {"next": "15"}}
    assert "never installed" in explain_command_not_found(log, installed=False, pkg=ok_pkg)
    assert "Root directory" in explain_command_not_found(log, installed=True, pkg=ok_pkg)


def _django_repo(root, settings, frontend=True):
    import json
    (root / "proj").mkdir()
    (root / "manage.py").write_text("os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'proj.settings')\n")
    (root / "requirements.txt").write_text("django\ngunicorn\n")
    (root / "proj" / "settings.py").write_text(settings)
    if frontend:
        (root / "frontend").mkdir()
        (root / "frontend" / "package.json").write_text(json.dumps({"scripts": {"build": "vite build"}}))
        (root / "frontend" / "package-lock.json").write_text("{}")


_RAILWAY_SETTINGS = """
import os
import dj_database_url
ALLOWED_HOSTS = [
    'isekai-tracker.up.railway.app',
    'localhost',
]
csrf_origins = os.getenv('CSRF_TRUSTED_ORIGINS', '')
if csrf_origins:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in csrf_origins.split(',')]
else:
    CSRF_TRUSTED_ORIGINS = ['https://isekai-tracker.up.railway.app']
DATABASES = {'default': dj_database_url.config(default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
STATIC_ROOT = BASE_DIR / 'staticfiles'
"""


def test_django_app_with_a_react_frontend_gets_it_built_and_its_settings_checked(tmp_path):
    from rover_engine.runtimes.detect import python_web_plan

    _django_repo(tmp_path, _RAILWAY_SETTINGS)
    plan = python_web_plan(str(tmp_path), "pip install -r requirements.txt", {}, ["isekai.example.app"])
    assert (plan.frontend_dir, plan.frontend_install, plan.frontend_build) == ("frontend", "npm ci", "npm run build")
    assert plan.post_build == "python manage.py collectstatic --noinput" and plan.django
    text = " ".join(plan.warnings)
    assert "ALLOWED_HOSTS without isekai.example.app" in text
    assert "set CSRF_TRUSTED_ORIGINS=https://isekai.example.app" in text
    assert "Set DATABASE_URL to a PostgreSQL database" in text
    df = render_dockerfile(BuildSpec(runtime="python", build_command="pip install -r requirements.txt",
                                     start_command="gunicorn proj.wsgi", frontend_dir=plan.frontend_dir,
                                     frontend_install=plan.frontend_install, frontend_build=plan.frontend_build,
                                     post_build_command=plan.post_build))
    assert "FROM node:22-bookworm-slim AS frontend" in df and "WORKDIR /src/frontend" in df
    assert "COPY --from=frontend --chown=rover:rover /src/ /app/" in df and "COPY --chown=rover:rover . ." not in df
    assert df.index("npm ci && npm run build") < df.index("FROM python:")
    assert df.index("pip install -r requirements.txt") < df.index("collectstatic --noinput ||")
    # collectstatic runs as rover and creates /app/staticfiles, so /app itself must be rover's.
    assert "-m rover && chown rover:rover /app" in df and df.index("chown rover:rover /app") < df.index("USER rover")


def test_django_settings_read_from_the_environment_are_not_flagged_once_set(tmp_path):
    from rover_engine.runtimes.detect import python_web_plan

    _django_repo(tmp_path, "import os\nALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', '').split(',')\n"
                           "CSRF_TRUSTED_ORIGINS = os.getenv('CSRF_ORIGINS', '').split(',')\n", frontend=False)
    unset = python_web_plan(str(tmp_path), "", {}, ["a.example.app"])
    assert any("ALLOWED_HOSTS=a.example.app" in w for w in unset.warnings)
    done = python_web_plan(str(tmp_path), "", {"ALLOWED_HOSTS": "a.example.app", "CSRF_ORIGINS": "https://a.example.app"},
                           ["a.example.app"])
    assert done.warnings == [] and not done.frontend_dir and not done.post_build
    wildcard = tmp_path / "w"
    wildcard.mkdir()
    _django_repo(wildcard, "ALLOWED_HOSTS = ['.example.app']\n", frontend=False)
    assert python_web_plan(str(wildcard), "", {}, ["a.example.app"]).warnings == []


_STRICT_SETTINGS = """import os
ALLOWED_HOSTS = ['*']
SECRET_KEY = os.environ.get('SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured('SECRET_KEY must be set.')
API = os.environ['API_TOKEN']
OPT = os.environ['OPT'] if 'OPT' in os.environ else None
DEBUG = env.bool('DEBUG', default=False)
PORT_ = os.environ['PORT']
# OLD = os.environ['OLD']
try:
    X = os.environ['X']
except KeyError:
    X = ''
"""


def test_django_settings_that_cannot_start_without_a_variable_are_reported(tmp_path):
    from rover_engine.runtimes.detect import python_web_plan

    _django_repo(tmp_path, _STRICT_SETTINGS, frontend=False)
    assert python_web_plan(str(tmp_path), "", {}, ["a.example.app"]).missing_env == ["API_TOKEN", "SECRET_KEY"]
    done = python_web_plan(str(tmp_path), "", {"SECRET_KEY": "s", "API_TOKEN": "t"}, ["a.example.app"])
    assert done.missing_env == []


def test_build_command_that_already_builds_the_frontend_is_left_alone(tmp_path):
    from rover_engine.runtimes.detect import python_web_plan

    _django_repo(tmp_path, "ALLOWED_HOSTS = ['*']\n")
    plan = python_web_plan(str(tmp_path), "pip install -r requirements.txt && cd frontend && npm ci && npm run build",
                           {}, ["a.example.app"])
    assert plan.frontend_dir == ""


def test_node_dependencies_install_in_their_own_layer_before_the_source(tmp_path):
    import json

    from rover_engine.runtimes.detect import fast_install, install_layer_files

    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"build": "next build"}, "dependencies": {"next": "16"}}))
    (tmp_path / "package-lock.json").write_text("{}")
    (tmp_path / ".npmrc").write_text("")
    files = install_layer_files(str(tmp_path))
    assert files == ("package.json", "package-lock.json", ".npmrc")
    df = render_dockerfile(BuildSpec(runtime="node", build_command="npm run build", install_command=fast_install("npm ci"),
                                     install_files=files))
    lines = df.splitlines()
    first = lines.index('COPY --chown=rover:rover ["package.json", "package-lock.json", ".npmrc", "./"]')
    install = next(i for i, ln in enumerate(lines) if "npm ci --prefer-offline --no-audit --no-fund" in ln)
    source = lines.index("COPY --chown=rover:rover . .")
    build = next(i for i, ln in enumerate(lines) if "npm run build" in ln and "RUN" in ln)
    assert first < install < source < build
    # A postinstall that may read the source (prisma generate ...) keeps the old order.
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"postinstall": "prisma generate"}}))
    assert install_layer_files(str(tmp_path)) == ()
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"ui": "file:../ui"}}))
    assert install_layer_files(str(tmp_path)) == ()
    assert fast_install("pnpm install --frozen-lockfile") == "pnpm install --frozen-lockfile --prefer-offline"
    assert fast_install("yarn install --immutable") == "yarn install --immutable"
    assert fast_install("bun install --frozen-lockfile") == "bun install --frozen-lockfile"


def test_next_compiler_download_is_cached_and_telemetry_is_off():
    df = render_dockerfile(BuildSpec(runtime="node", build_command="npm run build", cache_key="org1"))
    assert "id=rover-org1-next-swc,target=/home/rover/.cache/next-swc" in df
    assert "NEXT_TELEMETRY_DISABLED=1" in df


_DJANGO_FILES = {"manage.py": "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'isekai_tracker.settings')\n",
                 "requirements.txt": "Django==6.0\ngunicorn\n"}
_RAILWAY_TOML = """[build]
buildCommand = "pip install -r requirements.txt && cd frontend && npm ci && npm run build && cd .. && python manage.py collectstatic --noinput"

[deploy]
startCommand = "python manage.py migrate && gunicorn isekai_tracker.wsgi --log-file -"
"""


def test_commands_declared_for_railway_render_or_heroku_are_suggested():
    d = detect(DictRepo({**_DJANGO_FILES, "railway.toml": _RAILWAY_TOML}))
    assert d.framework == "django" and "railway.toml" in d.evidence
    assert d.build_command.endswith("npm run build && cd .. && python manage.py collectstatic --noinput")
    assert d.start_command == "python manage.py migrate && gunicorn isekai_tracker.wsgi --log-file -"
    railway_json = json.dumps({"deploy": {"startCommand": "gunicorn app.wsgi"}})
    d = detect(DictRepo({**_DJANGO_FILES, "railway.json": railway_json}))
    assert d.start_command == "gunicorn app.wsgi" and d.build_command == "pip install -r requirements.txt"
    render = "services:\n  - type: web\n    buildCommand: ./build.sh\n    startCommand: gunicorn x.wsgi\n"
    d = detect(DictRepo({**_DJANGO_FILES, "render.yaml": render}))
    assert (d.build_command, d.start_command) == ("./build.sh", "gunicorn x.wsgi")
    d = detect(DictRepo({**_DJANGO_FILES, "Procfile": "release: python manage.py migrate\nweb: gunicorn x.wsgi\n"}))
    assert d.start_command == "python manage.py migrate && gunicorn x.wsgi" and "Procfile" in d.evidence
    assert detect(DictRepo({**_DJANGO_FILES, "railway.toml": "not = [toml"})).start_command == (
        "python manage.py migrate --noinput && gunicorn isekai_tracker.wsgi:application --bind 0.0.0.0:${PORT}")


def test_python_build_command_that_runs_npm_gets_node_in_the_image():
    df = render_dockerfile(BuildSpec(runtime="python", start_command="gunicorn x.wsgi",
                                     build_command="pip install -r requirements.txt && cd frontend && npm ci && npm run build"))
    assert "COPY --from=node:22-bookworm-slim /usr/local/bin/node /usr/local/bin/node" in df
    assert df.index("/usr/local/bin/npm") < df.index("USER rover") < df.index("npm run build")
    plain = render_dockerfile(BuildSpec(runtime="python", build_command="pip install -r requirements.txt",
                                        start_command="gunicorn x.wsgi"))
    assert "node" not in plain
