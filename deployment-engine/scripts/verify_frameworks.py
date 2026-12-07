"""Real-Docker framework verification under Rover's production container profile.

For each sample app (written to a temp dir, never into a customer repo):
  detect -> render Rover's Dockerfile -> docker build (BuildKit, build env as a secret) ->
  docker run with HardeningProfile.run_args() (read-only rootfs, uid 10001, cap-drop ALL, limits) on an
  rvr-bridged network -> HTTP GET / must return < 500 and contain the app's marker -> docker stop timing.

A framework is reported PASS only when its container served the marker over HTTP. Needs Docker and
internet access (base images, npm/PyPI). Not part of the unit suite. Cleans up images/containers/networks.

    python scripts/verify_frameworks.py                 # all
    python scripts/verify_frameworks.py express fastapi # some
    python scripts/verify_frameworks.py --json out.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rover_engine.builders.dockerfile_gen import (SPA_SERVER_PATH, SPA_SERVER_SOURCE, BuildSpec,  # noqa: E402
                                                  render_dockerfile)
from rover_engine.orchestration.docker_runtime import bridge_name  # noqa: E402
from rover_engine.runtimes.detect import (DirectoryRepo, detect, explain_command_not_found,  # noqa: E402
                                         find_js_workspace_root, missing_build_cli, node_install_command,
                                         node_install_step, pinned_package_manager)
from rover_engine.security.profile import HardeningProfile, ResourceLimits, assert_safe  # noqa: E402

PORT = 10000
NET = os.environ.get("FWVERIFY_NET", "rover-net-fwverify")
M = "ROVER-FW-OK"  # marker every sample app prints


def pkg(deps: dict, scripts: dict | None = None, dev: dict | None = None, **extra) -> str:
    body = {"name": "sample", "version": "1.0.0", "private": True, "scripts": scripts or {}, "dependencies": deps,
            **extra}
    if dev:
        body["devDependencies"] = dev
    return json.dumps(body, indent=1)


EXPRESS_JS = f"""const express = require('express'); const app = express();
app.get('/', (req, res) => res.send('{M} express'));
const s = app.listen(process.env.PORT || 3000, '0.0.0.0');
process.on('SIGTERM', () => s.close(() => process.exit(0)));"""

APPS: dict[str, dict[str, str]] = {
    # ---------------- Node.js servers ----------------
    "node-http": {
        "package.json": pkg({}, {"start": "node server.js"}),
        "server.js": f"require('http').createServer((q, r) => r.end('{M} node')).listen(process.env.PORT, '0.0.0.0');",
    },
    "express": {"package.json": pkg({"express": "^4.21.2"}, {"start": "node server.js"}), "server.js": EXPRESS_JS},
    "express-pnpm": {"package.json": pkg({"express": "^4.21.2"}, {"start": "node server.js"}, packageManager="pnpm@9.15.0"),
                     "server.js": EXPRESS_JS, "@lock": "pnpm"},
    "express-yarn": {"package.json": pkg({"express": "^4.21.2"}, {"start": "node server.js"}),
                     "server.js": EXPRESS_JS, "@lock": "yarn"},
    "express-bun": {"package.json": pkg({"express": "^4.21.2"}, {"start": "node server.js"}),
                    "server.js": EXPRESS_JS, "@lock": "bun"},
    "express-npm-lock": {"package.json": pkg({"express": "^4.21.2"}, {"start": "node server.js"}),
                         "server.js": EXPRESS_JS, "@lock": "npm"},
    "nestjs": {
        "package.json": pkg({"@nestjs/common": "^10.4.15", "@nestjs/core": "^10.4.15", "@nestjs/platform-express": "^10.4.15",
                             "reflect-metadata": "^0.2.2", "rxjs": "^7.8.1"},
                            {"build": "tsc -p tsconfig.json", "start": "node dist/main.js", "start:prod": "node dist/main.js"},
                            {"typescript": "^5.7.3", "@types/node": "^22.10.0"}),
        "nest-cli.json": "{}",
        "tsconfig.json": json.dumps({"compilerOptions": {"module": "commonjs", "target": "ES2021", "outDir": "./dist",
                                                         "emitDecoratorMetadata": True, "experimentalDecorators": True,
                                                         "skipLibCheck": True}, "include": ["src"]}),
        "src/main.ts": "import 'reflect-metadata'; import { NestFactory } from '@nestjs/core'; import { AppModule } from './app.module';\n"
                       "async function bootstrap() { const app = await NestFactory.create(AppModule); app.enableShutdownHooks();"
                       " await app.listen(process.env.PORT || 3000, '0.0.0.0'); }\nbootstrap();\n",
        "src/app.module.ts": "import { Module, Controller, Get } from '@nestjs/common';\n"
                             f"@Controller() class AppController {{ @Get() hi() {{ return '{M} nestjs'; }} }}\n"
                             "@Module({ controllers: [AppController] }) export class AppModule {}\n",
    },
    "next-app-router": {
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "next start"}),
        "next.config.mjs": "export default {};\n",
        "app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "app/page.js": f"export const dynamic = 'force-dynamic';\nexport default function P() {{ return <p>{M} next-app {{new Date().getTime() > 0 ? 'ssr' : ''}}</p>; }}\n",
    },
    "next-pages-router": {
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "next start"}),
        "pages/index.js": f"export async function getServerSideProps() {{ return {{ props: {{ t: Date.now() }} }}; }}\n"
                          f"export default function P({{t}}) {{ return <p>{M} next-pages {{t}}</p>; }}\n",
    },
    # ---------------- Next.js (deploy failure 2026-12-07: `next: not found`) ----------------
    "next-npm-runbuild": {  # the failing service: build command typed as just `npm run build`
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "next start"}),
        "app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "app/page.js": f"export const dynamic = 'force-dynamic';\nexport default function P() {{ return <p>{M} next-npm-runbuild {{Date.now()}}</p>; }}\n",
        "@lock": "npm", "@build": "npm run build", "@start": "npm start",
    },
    "next-devdeps-nodeenv": {  # next in devDependencies + NODE_ENV=production set by the customer
        "package.json": pkg({"react": "^19.0.0", "react-dom": "^19.0.0"}, {"build": "next build", "start": "next start"},
                            dev={"next": "^15.1.0"}),
        "pages/index.js": f"export async function getServerSideProps() {{ return {{ props: {{ t: Date.now() }} }}; }}\nexport default function P({{t}}) {{ return <p>{M} next-devdeps-nodeenv {{t}}</p>; }}\n",
        "@lock": "npm", "@build": "npm run build", "@env": "NODE_ENV=production",
    },
    "next-pnpm": {
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "next start"}, packageManager="pnpm@9.15.0"),
        "app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "app/page.js": f"export const dynamic = 'force-dynamic';\nexport default function P() {{ return <p>{M} next-pnpm {{Date.now()}}</p>; }}\n",
        "@lock": "pnpm", "@build": "pnpm run build",
    },
    "next-yarn": {
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "next start"}),
        "app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "app/page.js": f"export const dynamic = 'force-dynamic';\nexport default function P() {{ return <p>{M} next-yarn {{Date.now()}}</p>; }}\n",
        "@lock": "yarn", "@build": "yarn build",
    },
    "next-bun": {
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "next start"}),
        "app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "app/page.js": f"export const dynamic = 'force-dynamic';\nexport default function P() {{ return <p>{M} next-bun {{Date.now()}}</p>; }}\n",
        "@lock": "bun", "@build": "bun run build", "@start": "bun run start",
    },
    "next-monorepo-pnpm": {  # apps/web uses packages/shared (workspace:*); lockfile only at the root
        "package.json": pkg({}, {}, packageManager="pnpm@9.15.0"),
        "pnpm-workspace.yaml": "packages:\n  - 'apps/*'\n  - 'packages/*'\n",
        "packages/shared/package.json": json.dumps({"name": "@acme/shared", "version": "1.0.0", "main": "index.js"}),
        "packages/shared/index.js": f"module.exports = {{ label: '{M} next-monorepo' }};\n",
        "apps/web/package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0",
                                      "@acme/shared": "workspace:*"}, {"build": "next build", "start": "next start"}),
        "apps/web/next.config.mjs": "export default { transpilePackages: ['@acme/shared'] };\n",
        "apps/web/app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "apps/web/app/page.js": "import { label } from '@acme/shared';\nexport const dynamic = 'force-dynamic';\n"
                                "export default function P() { return <p>{label} {Date.now()}</p>; }\n",
        "@lock": "pnpm", "@root": "apps/web", "@build": "pnpm run build", "@start": "pnpm start",
    },
    "next-missing-dep": {  # invalid on purpose: build script runs next, next declared nowhere
        "package.json": pkg({"react": "^19.0.0", "react-dom": "^19.0.0"}, {"build": "next build", "start": "next start"}),
        "app/page.js": "export default function P() { return <p>x</p>; }\n",
        "@lock": "npm", "@build": "npm run build", "@reject": "does not declare `next`",
    },
    "next-standalone": {  # output: 'standalone' set by the customer; Rover still runs the full app
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "next start"}),
        "next.config.mjs": "export default { output: 'standalone' };\n",
        "app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "app/page.js": f"export const dynamic = 'force-dynamic';\nexport default function P() {{ return <p>{M} next-standalone {{Date.now()}}</p>; }}\n",
        "@lock": "npm",
    },
    "next-custom-server": {  # start script runs the customer's own server.js around next()
        "package.json": pkg({"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0"},
                            {"build": "next build", "start": "node server.js"}),
        "server.js": "const http = require('http'); const next = require('next');\n"
                     "const app = next({ dev: false }); const handle = app.getRequestHandler();\n"
                     "app.prepare().then(() => { const s = http.createServer((q, r) => handle(q, r))"
                     ".listen(process.env.PORT || 3000, '0.0.0.0');\n"
                     "  process.on('SIGTERM', () => s.close(() => process.exit(0))); });\n",
        "app/layout.js": "export default function L({children}) { return <html><body>{children}</body></html>; }\n",
        "app/page.js": f"export const dynamic = 'force-dynamic';\nexport default function P() {{ return <p>{M} next-custom-server {{Date.now()}}</p>; }}\n",
        "@lock": "npm",
    },
    "nuxt": {
        "package.json": pkg({"nuxt": "^3.15.0", "vue": "^3.5.13"}, {"build": "nuxt build", "start": "node .output/server/index.mjs"}),
        "nuxt.config.ts": "export default defineNuxtConfig({ telemetry: false, devtools: { enabled: false } })\n",
        "app.vue": f"<template><div>{M} nuxt</div></template>\n",
    },
    # npm 10/11 cannot resolve Nuxt's dependency tree without a lockfile ("reading 'edgesOut'", even on the host),
    # so Nuxt is verified the way many Nuxt projects ship: pnpm with a committed pnpm-lock.yaml.
    "nuxt-pnpm": {
        "package.json": pkg({"nuxt": "^3.17.0", "vue": "^3.5.13"}, {"build": "nuxt build", "start": "node .output/server/index.mjs"},
                            packageManager="pnpm@9.15.0"),
        "nuxt.config.ts": "export default defineNuxtConfig({ telemetry: false, devtools: { enabled: false } })\n",
        "app.vue": f"<template><div>{M} nuxt</div></template>\n",
        "@lock": "pnpm",
    },
    "remix": {
        "package.json": pkg({"@remix-run/node": "^2.15.2", "@remix-run/react": "^2.15.2", "@remix-run/serve": "^2.15.2",
                             "isbot": "^5.1.17", "react": "^18.3.1", "react-dom": "^18.3.1"},
                            {"build": "remix vite:build", "start": "remix-serve ./build/server/index.js"},
                            {"@remix-run/dev": "^2.15.2", "vite": "^5.4.11"}, type="module"),
        "vite.config.js": "import { vitePlugin as remix } from '@remix-run/dev'; import { defineConfig } from 'vite';\n"
                          "export default defineConfig({ plugins: [remix()] });\n",
        "app/root.jsx": "import { Links, Meta, Outlet, Scripts } from '@remix-run/react';\n"
                        "export default function App() { return <html><head><Meta /><Links /></head><body><Outlet /><Scripts /></body></html>; }\n",
        "app/routes/_index.jsx": f"export default function I() {{ return <p>{M} remix</p>; }}\n",
    },
    # ---------------- Front-ends served by Rover's Node.js server ----------------
    "vite-react": {
        "package.json": pkg({"react": "^18.3.1", "react-dom": "^18.3.1"}, {"build": "vite build"},
                            {"vite": "^5.4.11", "@vitejs/plugin-react": "^4.3.4"}, type="module"),
        "vite.config.js": "import { defineConfig } from 'vite'; import react from '@vitejs/plugin-react';\nexport default defineConfig({ plugins: [react()] });\n",
        "index.html": f"<!doctype html><html><body><div id=root>{M} vite-react</div><script type=module src=/src/main.jsx></script></body></html>",
        "src/main.jsx": "import { createRoot } from 'react-dom/client';\ncreateRoot(document.getElementById('root')).render(<p>hi</p>);\n",
    },
    "astro": {
        "package.json": pkg({"astro": "^5.1.1"}, {"build": "astro build"}, type="module"),
        "astro.config.mjs": "import { defineConfig } from 'astro/config';\nexport default defineConfig({});\n",
        "src/pages/index.astro": f"<html><body><p>{M} astro</p></body></html>\n",
    },
    # ---------------- Python ----------------
    "fastapi": {
        "requirements.txt": "fastapi==0.115.12\nuvicorn==0.34.2\n",
        "main.py": f"from fastapi import FastAPI\napp = FastAPI()\n@app.get('/')\ndef root():\n    return '{M} fastapi'\n",
    },
    "fastapi-uv": {
        "pyproject.toml": "[project]\nname='sample'\nversion='0.1.0'\nrequires-python='>=3.11'\ndependencies=['fastapi==0.115.12','uvicorn==0.34.2']\n",
        "main.py": f"from fastapi import FastAPI\napp = FastAPI()\n@app.get('/')\ndef root():\n    return '{M} fastapi-uv'\n",
        "@lock": "uv",
    },
    "flask": {
        "requirements.txt": "flask==3.1.0\ngunicorn==23.0.0\n",
        "app.py": f"from flask import Flask\napp = Flask(__name__)\n@app.get('/')\ndef root():\n    return '{M} flask'\n",
    },
    "django": {
        "requirements.txt": "django==5.1.4\ngunicorn==23.0.0\n",
        "manage.py": "import os, sys\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')\n"
                     "from django.core.management import execute_from_command_line\nexecute_from_command_line(sys.argv)\n",
        "mysite/__init__.py": "",
        "mysite/settings.py": "SECRET_KEY='sample-not-secret'\nDEBUG=False\nALLOWED_HOSTS=['*']\nROOT_URLCONF='mysite.urls'\n"
                              "INSTALLED_APPS=[]\nMIDDLEWARE=[]\nDATABASES={}\nWSGI_APPLICATION='mysite.wsgi.application'\n",
        "mysite/urls.py": f"from django.http import HttpResponse\nfrom django.urls import path\nurlpatterns=[path('', lambda r: HttpResponse('{M} django'))]\n",
        "mysite/wsgi.py": "import os\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')\n"
                          "from django.core.wsgi import get_wsgi_application\napplication = get_wsgi_application()\n",
    },
    "python-plain": {
        "requirements.txt": "\n",
        "main.py": "import http.server, os\nclass H(http.server.BaseHTTPRequestHandler):\n    def do_GET(self):\n"
                   f"        self.send_response(200); self.end_headers(); self.wfile.write(b'{M} python')\n"
                   "http.server.HTTPServer(('0.0.0.0', int(os.environ['PORT'])), H).serve_forever()\n",
    },
    "pipenv": {
        "Pipfile": "[[source]]\nurl='https://pypi.org/simple'\nverify_ssl=true\nname='pypi'\n[packages]\nflask='==3.1.0'\ngunicorn='==23.0.0'\n",
        "app.py": f"from flask import Flask\napp = Flask(__name__)\n@app.get('/')\ndef root():\n    return '{M} pipenv'\n",
    },
    "pipenv-lock": {
        "Pipfile": "[[source]]\nurl='https://pypi.org/simple'\nverify_ssl=true\nname='pypi'\n[packages]\nflask='==3.1.0'\ngunicorn='==23.0.0'\n",
        "app.py": f"from flask import Flask\napp = Flask(__name__)\n@app.get('/')\ndef root():\n    return '{M} pipenv-lock'\n",
        "@lock": "pipenv",
    },
    "spring-boot": {
        "pom.xml": """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <parent><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-parent</artifactId><version>3.4.1</version></parent>
  <groupId>demo</groupId><artifactId>sbdemo</artifactId><version>1.0.0</version>
  <properties><java.version>21</java.version></properties>
  <dependencies><dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-web</artifactId></dependency></dependencies>
  <build><plugins><plugin><groupId>org.springframework.boot</groupId><artifactId>spring-boot-maven-plugin</artifactId></plugin></plugins></build>
</project>
""",
        "src/main/java/demo/App.java": "package demo;\nimport org.springframework.boot.SpringApplication;\n"
            "import org.springframework.boot.autoconfigure.SpringBootApplication;\n"
            "import org.springframework.web.bind.annotation.*;\n"
            f"@SpringBootApplication @RestController public class App {{\n"
            f"  @GetMapping(\"/\") public String hi() {{ return \"{M} spring\"; }}\n"
            "  public static void main(String[] a) { SpringApplication.run(App.class, a); }\n}\n",
    },
}
# Compiled runtimes reuse the repository fixtures (deployment-engine/tests/fixtures).
FIXTURE_APPS = {"go": "go", "java-maven": "java-maven", "java-gradle": "java-gradle", "rust": "rust"}


def sh(args: list[str], timeout: float = 1800, cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd, encoding="utf-8",
                          errors="replace")


def tool(name: str) -> str:
    """Host tool path (npm/npx are .cmd shims on Windows, which subprocess cannot find by bare name)."""
    return shutil.which(name) or name


def write_app(name: str, dest: Path) -> None:
    if name in FIXTURE_APPS:
        shutil.copytree(ROOT / "tests" / "fixtures" / FIXTURE_APPS[name], dest)
        return
    lock = None
    for rel, content in APPS[name].items():
        if rel == "@lock":
            lock = content
            continue
        if rel.startswith("@"):
            continue
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    # Real projects commit a lockfile; generate one the way a developer would (host tools, in the temp dir).
    if lock == "npm":
        r = sh([tool("npm"), "install", "--package-lock-only", "--no-audit", "--no-fund"], cwd=str(dest), timeout=600)
    elif lock == "pnpm":
        r = sh([tool("npx"), "-y", "pnpm@9.15.0", "install", "--lockfile-only"], cwd=str(dest), timeout=600)
    elif lock == "yarn":
        r = sh([tool("npx"), "-y", "yarn@1.22.22", "install", "--ignore-scripts", "--no-progress"], cwd=str(dest), timeout=600)
        shutil.rmtree(dest / "node_modules", ignore_errors=True)
    elif lock == "bun":
        r = sh([tool("npx"), "-y", "bun@1", "install", "--lockfile-only"], cwd=str(dest), timeout=600)
    elif lock == "pipenv":
        r = sh([tool("uvx"), "--python", "3.12", "pipenv", "lock"], cwd=str(dest), timeout=900)
    elif lock == "uv":
        r = sh([tool("uv"), "lock"], cwd=str(dest), timeout=600)
    else:
        return
    if r.returncode:
        raise RuntimeError(f"could not create {lock} lockfile: {r.stderr[-400:]}")


def verify(name: str) -> dict:
    res: dict = {"app": name, "status": "FAIL", "stage": "detect"}
    tmp = Path(tempfile.mkdtemp(prefix=f"rover-fw-{name}-"))
    ctx = tmp / "src"
    tag = f"rover-fwverify/{name}:latest"
    cname = f"rover-fwverify-{name}"
    try:
        if name not in FIXTURE_APPS:
            ctx.mkdir()
        write_app(name, ctx)
        meta = APPS.get(name, {})
        top = ctx
        ctx = top / meta["@root"] if meta.get("@root") else top
        repo = DirectoryRepo(str(ctx))
        d = detect(repo)
        if d is None:
            res["error"] = "nothing detected"
            return res
        res.update(runtime=d.runtime, framework=d.framework, package_manager=d.package_manager,
                   build=d.build_command, start=d.start_command, supported=d.supported, notes=d.notes)
        if not d.supported:
            res.update(status="UNSUPPORTED", stage="detect", error=" ".join(d.notes))
            return res
        res["stage"] = "dockerfile"
        build_command = meta.get("@build", d.build_command)
        start_command = meta.get("@start", d.start_command)
        install_command, app_dir, build_ctx = "", "", ctx
        if d.runtime == "node":  # same steps as backend/app/workers/pipeline.py
            ws_root = find_js_workspace_root(str(top), str(ctx))
            if ws_root:
                build_ctx, app_dir = Path(ws_root), ctx.relative_to(ws_root).as_posix()
            pm, install, lockfile = node_install_command(DirectoryRepo(str(build_ctx)))
            install_command = node_install_step(build_command, install) or ""
            app_pkg = json.loads((ctx / "package.json").read_text(encoding="utf-8"))
            ws_pkgs = (json.loads((build_ctx / "package.json").read_text(encoding="utf-8")),) if ws_root else ()
            missing = missing_build_cli(app_pkg, *ws_pkgs)
            res.update(install=install_command or "by build command", lockfile=lockfile, app_dir=app_dir,
                       build=build_command, start=start_command)
            if missing:
                res.update(stage="preflight", error=f"build script runs `{missing[0]}`; package.json does not declare `{missing[1]}`")
                if meta.get("@reject") and meta["@reject"] in res["error"]:
                    res["status"] = "PASS (rejected)"
                return res
        spec = BuildSpec(runtime=d.runtime, build_command=build_command, start_command=start_command,
                         publish_directory=d.publish_directory, language_version=d.language_version, port=PORT,
                         package_manager=pinned_package_manager(DirectoryRepo(str(build_ctx))), cache_key="fwverify",
                         install_command=install_command, app_dir=app_dir)
        (tmp / "Dockerfile.rover").write_text(render_dockerfile(spec), encoding="utf-8")
        if SPA_SERVER_PATH in (start_command or ""):
            (ctx / ".rover").mkdir(exist_ok=True)
            (ctx / SPA_SERVER_PATH).write_text(SPA_SERVER_SOURCE, encoding="utf-8")
        extra_env = "".join(f"export {kv.split('=', 1)[0]}='{kv.split('=', 1)[1]}'\n" for kv in meta.get("@env", "").split() if "=" in kv)
        (tmp / "build.env").write_text("export SAMPLE_BUILD_VAR='1'\n" + extra_env, encoding="utf-8")

        res["stage"] = "build"
        t0 = time.monotonic()
        # FWVERIFY_BUILDER=rover-builder builds on the production builder (capped, firewalled), as the worker does.
        builder = os.environ.get("FWVERIFY_BUILDER")
        build_cmd = ["docker", "buildx", "build", "--builder", builder, "--load"] if builder else ["docker", "build"]
        b = sh([*build_cmd, "--progress=plain", "-f", str(tmp / "Dockerfile.rover"), "-t", tag,
                "--label", "rover.fwverify=true", "--secret", f"id=rover_env,src={tmp / 'build.env'}", str(build_ctx)],
               timeout=1800)
        res["build_seconds"] = round(time.monotonic() - t0)
        if b.returncode:
            res["error"] = b.stdout[-1500:] + b.stderr[-1500:]
            if d.runtime == "node":
                hint = explain_command_not_found(b.stdout[-6000:] + b.stderr[-6000:], installed=True,
                                                 pkg=json.loads((ctx / "package.json").read_text(encoding="utf-8")))
                if hint:
                    res["error"] = "Rover: " + hint + "\n" + res["error"]
            return res
        res["image_mb"] = round(int(sh(["docker", "image", "inspect", "-f", "{{.Size}}", tag]).stdout.strip() or 0) / 1e6)

        res["stage"] = "run"
        profile = HardeningProfile(limits=ResourceLimits(memory_mb=512, cpu_millicores=1000), network=NET)
        if d.framework == "next" and SPA_SERVER_PATH not in (start_command or ""):
            profile.tmpfs_paths = ("/tmp", f"/app/{app_dir}/.next/cache" if app_dir else "/app/.next/cache")  # as the pipeline
        args = ["docker", "run", "-d", "--name", cname, "-e", f"PORT={PORT}", "-p", f"127.0.0.1::{PORT}",
                *profile.run_args(), tag]
        assert_safe(args)
        r = sh(args, timeout=120)
        if r.returncode:
            res["error"] = r.stderr[-800:]
            return res
        host_port = sh(["docker", "port", cname, str(PORT)]).stdout.splitlines()[0].rsplit(":", 1)[-1].strip()

        res["stage"] = "health"
        t0, body, status = time.monotonic(), "", None
        while time.monotonic() - t0 < 120:
            st = sh(["docker", "inspect", "-f", "{{.State.Status}}", cname]).stdout.strip()
            if st in ("exited", "dead"):
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{host_port}/", timeout=5) as resp:
                    status, body = resp.status, resp.read(4000).decode("utf-8", "replace")
                    break
            except urllib.error.HTTPError as e:
                status, body = e.code, e.read(2000).decode("utf-8", "replace")
                break
            except OSError:
                time.sleep(1)
        res["startup_seconds"] = round(time.monotonic() - t0, 1)
        res["http_status"] = status
        marker_ok = M in body or (name in FIXTURE_APPS and status == 200)  # repo fixtures answer "ok <name>"
        res["body"] = body[:80]
        if status is None or status >= 500 or not marker_ok:
            res["error"] = f"HTTP {status}; body: {body[:300]!r}; logs: " + sh(["docker", "logs", "--tail", "40", cname]).stdout[-1500:] \
                + sh(["docker", "logs", "--tail", "40", cname]).stderr[-1500:]
            return res

        res["stage"] = "stop"
        t0 = time.monotonic()
        sh(["docker", "stop", "-t", "10", cname], timeout=60)
        res["stop_seconds"] = round(time.monotonic() - t0, 1)
        res["exit_code"] = sh(["docker", "inspect", "-f", "{{.State.ExitCode}}", cname]).stdout.strip()
        res["status"] = "PASS"
        res["stage"] = "done"
        return res
    except Exception as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {exc}"[:1500]
        return res
    finally:
        sh(["docker", "rm", "-f", cname])
        sh(["docker", "rmi", "-f", tag])
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    argv = sys.argv[1:]
    out = None
    if "--json" in argv:
        i = argv.index("--json")
        out = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    names = argv or [*APPS, *FIXTURE_APPS]
    sh(["docker", "network", "create", "-o", f"com.docker.network.bridge.name={bridge_name(NET)}",
        "--label", "rover.fwverify=true", NET])
    results = []
    try:
        for n in names:
            r = verify(n)
            results.append(r)
            print(f"{r['status']:<11} {n:<20} {r.get('framework') or r.get('runtime') or '-':<14} stage={r['stage']:<7} "
                  f"build={r.get('build_seconds', '-')}s start={r.get('startup_seconds', '-')}s stop={r.get('stop_seconds', '-')}s "
                  f"img={r.get('image_mb', '-')}MB", flush=True)
            if r["status"] != "PASS" and r.get("error"):
                print("    " + r["error"][-600:].replace("\n", "\n    "), flush=True)
            if out:
                Path(out).write_text(json.dumps(results, indent=1), encoding="utf-8")
    finally:
        sh(["docker", "network", "rm", NET])
    return 0 if all(r["status"] == "PASS" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
