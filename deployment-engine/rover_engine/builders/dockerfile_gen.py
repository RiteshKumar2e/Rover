"""Generates Dockerfiles for detected runtimes.

Customer build/start commands are executed only inside BuildKit (build plane) and the
runtime container (runtime plane). They are embedded in JSON exec form so they cannot
inject extra Dockerfile instructions, and build-time environment variables are passed as a
BuildKit secret mount so they never land in image layers or history.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_NODE = "22"
# A shell command that runs a JavaScript package tool (npm ci, npx vite, yarn build, pnpm i ...).
_USES_JS_TOOL = re.compile(r"(^|&&|;|\|\||\s)(npm|npx|pnpm|yarn|corepack)\s")
DEFAULT_PYTHON = "3.12"
DEFAULT_GO = "1.23"
DEFAULT_RUST = "1"
DEFAULT_JAVA = "21"
SLIM_RUNTIME_IMAGE = "debian:bookworm-slim"
RUNTIME_UID = 10001


class BuildSpecError(ValueError):
    pass


@dataclass
class BuildSpec:
    runtime: str
    build_command: str = ""
    start_command: str = ""
    publish_directory: str = ""
    language_version: str | None = None
    port: int = 10000
    # e.g. "pnpm@10": installed in its own cached layer instead of corepack fetching "latest" every build.
    package_manager: str | None = None
    # Scopes the package-download caches (BuildKit cache mounts) so tenants never share them.
    cache_key: str | None = None
    # Node: dependency install run as its own step before the build command (from the lockfile's package
    # manager), when the build command does not install them itself. Empty = the build command does it.
    install_command: str = ""
    # Node workspace (monorepo) member: the build context is the workspace root, dependencies are installed
    # there, and the build and the running app use this sub-folder (e.g. "apps/web").
    app_dir: str = ""
    # Next.js: keep .next/cache (the compiler's incremental cache) in a BuildKit cache mount scoped to this
    # key (one service), so a rebuild recompiles only what changed. Empty = no build cache.
    next_cache_key: str = ""
    # Node: the files the dependency install reads (package.json, lockfile, .npmrc ...). Copied before the
    # rest of the source, so a change to the code alone reuses the installed node_modules layer (no
    # reinstall, and no transfer of it). Empty = copy everything first (e.g. a postinstall reads the source).
    install_files: tuple[str, ...] = ()
    # Python web app with a JavaScript front-end in this folder ("." = repository root): it is built in a
    # Node stage first and the result (without node_modules) becomes the app's source.
    frontend_dir: str = ""
    frontend_install: str = ""
    frontend_build: str = ""
    # Runs after the build command, e.g. Django's collectstatic. A failure is reported, not fatal.
    post_build_command: str = ""


def _check_command(name: str, cmd: str) -> None:
    if "\n" in cmd or "\r" in cmd or "\x00" in cmd:
        raise BuildSpecError(f"{name} must be a single line")
    if len(cmd) > 2000:
        raise BuildSpecError(f"{name} is too long")


def _major(version: str | None, default: str, pattern: str) -> str:
    if not version:
        return default
    m = re.search(pattern, version)
    return m.group(0) if m else default


def _sh(cmd: str) -> str:
    return json.dumps(["/bin/sh", "-c", cmd])


def _with_build_env(cmd: str, caches: str = "", uid: int | None = None) -> str:
    # The env file holds `export KEY='value'` lines; sourcing it scopes vars to this RUN only.
    # Secrets mount root-only (0400) by default: a build that runs as the non-root user must own it.
    owner = f",uid={uid},gid={uid},mode=0400" if uid is not None else ""
    return f"RUN --mount=type=secret,id=rover_env,required=false{owner} " + caches + _sh(
        f"if [ -f /run/secrets/rover_env ]; then . /run/secrets/rover_env; fi; {cmd}"
    )


_PM_RE = re.compile(r"(pnpm|yarn)@[0-9][0-9A-Za-z.\-]*")


def _node_toolchain(spec: BuildSpec) -> list[str]:
    """Package-manager setup, before the source is copied so the layer is reused by later builds."""
    lines = ["ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 NEXT_TELEMETRY_DISABLED=1", "RUN corepack enable || true"]
    if spec.package_manager:
        if not _PM_RE.fullmatch(spec.package_manager):
            raise BuildSpecError("Unsupported package manager pin")
        lines.append(f"RUN npm install -g --force --no-fund --no-audit {spec.package_manager}")
    if _uses_bun(spec):
        # The node image has no bun (corepack does not manage it); the npm package ships the official binary.
        lines.append("RUN npm install -g --no-fund --no-audit bun@1")
    return lines


def _uses_bun(spec: BuildSpec) -> bool:
    return any(re.match(r"\s*bunx?(\s|$)", part) for cmd in (spec.install_command, spec.build_command, spec.start_command)
               for part in re.split(r"&&|;|\|\|", cmd or ""))


def _node_caches(spec: BuildSpec, home: str, uid: int | None = None) -> str:
    """BuildKit cache mounts for npm / pnpm / yarn downloads, private to one cache key (organization)."""
    key = re.sub(r"[^A-Za-z0-9_-]", "", spec.cache_key or "")[:40]
    if not key:
        return ""
    owner = f",uid={uid},gid={uid}" if uid is not None else ""
    # next-swc: Next.js downloads its compiler there when the lockfile lacks the Linux build (~80 MB).
    dirs = {"npm": f"{home}/.npm", "pnpm": f"{home}/.local/share/pnpm/store", "yarn": f"{home}/.cache/yarn",
            "next-swc": f"{home}/.cache/next-swc"}
    return "".join(f"--mount=type=cache,id=rover-{key}-{name},target={path}{owner} " for name, path in dirs.items())


def _safe_relpath(path: str) -> str:
    p = (path or ".").strip().strip("/") or "."
    if ".." in p.split("/") or p.startswith("~"):
        raise BuildSpecError("Publish directory must stay inside the repository")
    if not re.fullmatch(r"[A-Za-z0-9._/\-]+", p):
        raise BuildSpecError("Publish directory contains unsupported characters")
    return p


# A customer env var like NODE_ENV=production would make every package manager skip devDependencies
# (next, typescript, vite, tailwind...) during the install, and the build then fails with "<tool>: not found".
_INSTALL_ENV_RESET = ("unset NODE_ENV NPM_CONFIG_PRODUCTION npm_config_production NPM_CONFIG_OMIT npm_config_omit "
                      "YARN_PRODUCTION yarn_production; ")


def render_dockerfile(spec: BuildSpec) -> str:
    _check_command("Build command", spec.build_command)
    _check_command("Start command", spec.start_command)
    _check_command("Install command", spec.install_command)

    if spec.runtime == "node":
        node = _major(spec.language_version, DEFAULT_NODE, r"\d+")
        lines = [
            "# syntax=docker/dockerfile:1.7",
            f"FROM node:{node}-bookworm-slim",
            "WORKDIR /app",
            f"RUN groupadd -g {RUNTIME_UID} rover && useradd -u {RUNTIME_UID} -g rover -m rover && chown rover:rover /app"
            # BuildKit creates missing parents of cache-mount targets as root; corepack then cannot write
            # ~/.cache/node and pnpm/yarn pinned via "packageManager" fail with EACCES. Own them up front.
            " && mkdir -p /home/rover/.cache /home/rover/.local/share /home/rover/.npm"
            " && chown -R rover:rover /home/rover/.cache /home/rover/.local /home/rover/.npm",
            *_node_toolchain(spec),
        ]
        layered = bool(spec.install_command and spec.install_files)
        if layered:
            files = [_safe_relpath(f) for f in spec.install_files]
            lines.append("COPY --chown=rover:rover " + json.dumps([*files, "./"]))  # exec form: any file name
        else:
            lines.append("COPY --chown=rover:rover . .")
        lines.append("USER rover")
        caches = _node_caches(spec, "/home/rover", RUNTIME_UID)
        if spec.install_command:
            # Installed at /app: the project root, or the workspace root for a monorepo member.
            lines.append(_with_build_env(_INSTALL_ENV_RESET + spec.install_command, caches, RUNTIME_UID))
        if layered:
            lines.append("COPY --chown=rover:rover . .")
        if spec.app_dir:
            lines.append(f"WORKDIR /app/{_safe_relpath(spec.app_dir)}")
        if spec.build_command:
            build_caches = caches
            next_key = re.sub(r"[^A-Za-z0-9_-]", "", spec.next_cache_key or "")[:60]
            if next_key:
                app = f"/app/{_safe_relpath(spec.app_dir)}" if spec.app_dir else "/app"
                # Created as the app user first: BuildKit would create a missing parent of the mount as root.
                lines.append(f"RUN mkdir -p {app}/.next")
                build_caches += (f"--mount=type=cache,id=rover-next-{next_key},target={app}/.next/cache,"
                                 f"uid={RUNTIME_UID},gid={RUNTIME_UID} ")
            lines.append(_with_build_env(spec.build_command, build_caches, RUNTIME_UID))
        # Only for the running app: during the build it would make npm/pnpm/yarn skip devDependencies
        # (TypeScript, Tailwind, bundlers) that most build scripts need.
        lines += ["ENV NODE_ENV=production", f"ENV PORT={spec.port}", f"EXPOSE {spec.port}",
                  f"CMD {_sh(spec.start_command or 'npm start')}"]
        return "\n".join(lines) + "\n"

    if spec.runtime == "python":
        py = _major(spec.language_version, DEFAULT_PYTHON, r"\d+\.\d+")
        for name, cmd in (("Front-end install command", spec.frontend_install),
                          ("Front-end build command", spec.frontend_build), ("Post-build command", spec.post_build_command)):
            _check_command(name, cmd)
        lines = ["# syntax=docker/dockerfile:1.7"]
        source = "COPY --chown=rover:rover . ."
        if spec.frontend_dir:
            folder = _safe_relpath(spec.frontend_dir)
            node = _major(None, DEFAULT_NODE, r"\d+")
            steps = " && ".join(c for c in (spec.frontend_install, spec.frontend_build) if c)
            lines += [f"FROM node:{node}-bookworm-slim AS frontend",
                      "ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0", "RUN corepack enable || true"]
            if re.match(r"\s*bunx?\s", steps + " "):
                lines.append("RUN npm install -g --no-fund --no-audit bun@1")
            lines += ["WORKDIR /src", "COPY . .", f"WORKDIR /src/{folder}" if folder != "." else "WORKDIR /src",
                      _with_build_env(_INSTALL_ENV_RESET + steps, _node_caches(spec, "/root")),
                      # Only the built output goes to the Python image, not the front-end's dependencies.
                      "RUN rm -rf node_modules"]
            source = "COPY --from=frontend --chown=rover:rover /src/ /app/"
        lines += [
            f"FROM python:{py}-slim",
            "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1",
            "WORKDIR /app",
            # /app itself must belong to rover too (COPY --chown only covers what it copies), or the build
            # command and collectstatic cannot create folders such as /app/staticfiles.
            f"RUN groupadd -g {RUNTIME_UID} rover && useradd -u {RUNTIME_UID} -g rover -m rover && chown rover:rover /app",
            "RUN python -m venv /opt/venv && chown -R rover:rover /opt/venv",
            "ENV PATH=/opt/venv/bin:$PATH",
        ]
        if _USES_JS_TOOL.search(f" {spec.build_command} ; {spec.start_command} "):
            # The build command builds a front-end itself (e.g. `pip install ... && cd frontend && npm ci && npm
            # run build`, as on Railway): bring Node.js, npm and corepack (yarn, pnpm) into the Python image.
            node_image = f"node:{_major(None, DEFAULT_NODE, r'[0-9]+')}-bookworm-slim"
            lines += [
                f"COPY --from={node_image} /usr/local/bin/node /usr/local/bin/node",
                f"COPY --from={node_image} /usr/local/lib/node_modules /usr/local/lib/node_modules",
                "RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm"
                " && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx"
                " && ln -s ../lib/node_modules/corepack/dist/corepack.js /usr/local/bin/corepack"
                " && (corepack enable || true) && node --version && npm --version",
                "ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0",
            ]
        lines += [source, "USER rover"]
        if spec.build_command:
            lines.append(_with_build_env(spec.build_command, uid=RUNTIME_UID))
        if spec.post_build_command:
            lines.append(_with_build_env(
                f"{spec.post_build_command} || echo 'Rover: `{spec.post_build_command}` failed (see above); the app "
                "is deployed without it. Run it in your build command to make it required.' >&2", uid=RUNTIME_UID))
        start = spec.start_command or "python main.py"
        if "gunicorn" in start:
            lines.append(f"RUN {_sh('pip show gunicorn >/dev/null 2>&1 || pip install gunicorn')}")
        lines += [f"ENV PORT={spec.port}", f"EXPOSE {spec.port}", f"CMD {_sh(start)}"]
        return "\n".join(lines) + "\n"

    if spec.runtime in ("go", "rust", "java"):
        return _compiled(spec)

    raise BuildSpecError(f"No generated Dockerfile for runtime '{spec.runtime}'")


def _runtime_stage(base: str) -> list[str]:
    return [f"FROM {base}",
            f"RUN groupadd -g {RUNTIME_UID} rover && useradd -u {RUNTIME_UID} -g rover -m rover",
            "WORKDIR /app"]


def _compiled(spec: BuildSpec) -> str:
    """Two-stage build: compile with the toolchain image, run on a slim image as a non-root user.
    The build command must leave its artifacts where the start command expects them under /app."""
    if not spec.start_command:
        raise BuildSpecError("A start command is required for this runtime")
    lines = ["# syntax=docker/dockerfile:1.7"]
    if spec.runtime == "go":
        go = _major(spec.language_version, DEFAULT_GO, r"\d+\.\d+")
        lines += [f"FROM golang:{go}-bookworm AS build", "WORKDIR /src", "ENV CGO_ENABLED=0",
                  "RUN mkdir -p /app", "COPY . .",
                  _with_build_env(spec.build_command or "go build -o /app/server ."),
                  *_runtime_stage(SLIM_RUNTIME_IMAGE), "COPY --from=build --chown=rover:rover /app/ /app/"]
    elif spec.runtime == "rust":
        rust = _major(spec.language_version, DEFAULT_RUST, r"\d+(\.\d+)?")
        collect = ("mkdir -p /app && find target/release -maxdepth 1 -type f -perm -u+x "
                   "-exec cp {} /app/ \\;")
        lines += [f"FROM rust:{rust}-bookworm AS build", "WORKDIR /src", "COPY . .",
                  _with_build_env(f"{spec.build_command or 'cargo build --release'} && {collect}"),
                  *_runtime_stage(SLIM_RUNTIME_IMAGE), "COPY --from=build --chown=rover:rover /app/ /app/"]
    else:  # java: the jar path in the start command is relative to the project root
        java = _major(spec.language_version, DEFAULT_JAVA, r"\d+")
        # Subshell so a failed build still fails the step; the copy itself tolerates missing dirs.
        collect = "(mkdir -p /out && for d in target build/libs; do if [ -d \"$d\" ]; then mkdir -p /out/$d && cp -r $d/. /out/$d/; fi; done)"
        toolchain = (f"gradle:8-jdk{java}" if spec.build_command.startswith("gradle ")
                     else f"maven:3.9-eclipse-temurin-{java}")
        lines += [f"FROM {toolchain} AS build", "WORKDIR /src", "COPY . .",
                  "RUN chmod +x mvnw gradlew 2>/dev/null || true",
                  _with_build_env(f"{spec.build_command} && {collect}" if spec.build_command else collect),
                  *_runtime_stage(f"eclipse-temurin:{java}-jre"), "COPY --from=build --chown=rover:rover /out/ /app/"]
    lines += ["USER rover", f"ENV PORT={spec.port}", f"EXPOSE {spec.port}", f"CMD {_sh(spec.start_command)}"]
    return "\n".join(lines) + "\n"


# Production server for front-end builds (React/Vite and other single-page apps). The pipeline writes it
# into the build context; the app then runs as a Node.js web service: node .rover/spa-server.mjs <dir>.
SPA_SERVER_PATH = ".rover/spa-server.mjs"
SPA_SERVER_SOURCE = (Path(__file__).with_name("spa_server.mjs")).read_text(encoding="utf-8")


def spa_start_command(publish_directory: str) -> str:
    """Start command that serves a front-end build directory with Rover's Node.js server."""
    return f"node {SPA_SERVER_PATH} {_safe_relpath(publish_directory or 'dist')}"


def env_file_for_build(env: dict[str, str]) -> str:
    """Shell-sourceable file of `export KEY='value'` lines with safe quoting."""
    out = []
    for key, value in env.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        out.append(f"export {key}='" + value.replace("'", "'\"'\"'") + "'")
    return "\n".join(out) + "\n"
