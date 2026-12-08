import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rover_engine.builders.dockerfile_gen import (BuildSpec, BuildSpecError, env_file_for_build,  # noqa: E402
                                                  render_dockerfile, spa_start_command)
from rover_engine.orchestration.docker_runtime import DockerEngine, parse_stats  # noqa: E402
from rover_engine.orchestration.runner import CommandResult  # noqa: E402
from rover_engine.routing.traefik import dynamic_config, generated_hostname, router_labels  # noqa: E402
from rover_engine.runtimes.detect import DictRepo, detect  # noqa: E402
from rover_engine.security.profile import HardeningProfile, ResourceLimits, assert_safe  # noqa: E402
from rover_engine.security.urls import UnsafeURLError, validate_git_url  # noqa: E402


# ---- runtime detection ------------------------------------------------------------------
def pkg(deps=None, scripts=None, **extra):
    return json.dumps({"dependencies": deps or {}, "scripts": scripts or {}, **extra})


def test_detect_express_with_pnpm():
    d = detect(DictRepo({"package.json": pkg({"express": "^4"}, {"start": "node server.js", "build": "tsc"}),
                         "pnpm-lock.yaml": ""}))
    assert d.runtime == "node" and d.framework == "express" and d.package_manager == "pnpm"
    assert d.build_command == "pnpm install --frozen-lockfile && pnpm run build"
    assert d.start_command == "pnpm run start"


def test_detect_nestjs_and_node_version():
    d = detect(DictRepo({"package.json": pkg({"@nestjs/core": "10"}, {"start": "nest start"}, engines={"node": ">=20"}),
                         "package-lock.json": ""}))
    assert d.framework == "nestjs" and d.language_version == ">=20" and d.build_command == "npm ci"


def test_detect_vite_react_as_node_web_service():
    d = detect(DictRepo({"package.json": pkg({"vite": "5", "react": "18"}, {"build": "vite build"})}))
    assert d.runtime == "node" and d.publish_directory == "dist" and d.build_command.endswith("npm run build")
    assert d.start_command == "node .rover/spa-server.mjs dist"


def test_detect_fastapi_flask_django():
    fa = detect(DictRepo({"requirements.txt": "fastapi\nuvicorn", "app/main.py": ""}))
    assert fa.framework == "fastapi" and "uvicorn app.main:app" in fa.start_command
    fl = detect(DictRepo({"requirements.txt": "Flask==3", "app.py": ""}))
    assert fl.framework == "flask" and fl.start_command.startswith("gunicorn app:app")
    dj = detect(DictRepo({"requirements.txt": "Django", "manage.py":
                          "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')"}))
    assert dj.framework == "django" and dj.start_command.startswith("python manage.py migrate --noinput && gunicorn mysite.wsgi:application")


def test_detect_pyproject_and_version():
    d = detect(DictRepo({"pyproject.toml": '[project]\nname="x"\ndependencies=["fastapi>=0.1"]',
                         ".python-version": "3.11"}))
    assert d.framework == "fastapi" and d.language_version == "3.11" and d.build_command == "pip install ."


def test_dockerfile_wins_and_reads_expose():
    d = detect(DictRepo({"Dockerfile": "FROM node\nARG TOKEN\nEXPOSE 3000\n", "package.json": pkg()}))
    assert d.runtime == "docker" and d.port == 3000 and any("TOKEN" in n for n in d.notes)


def test_plain_html_and_unknown():
    assert detect(DictRepo({"index.html": "<html>"})).runtime == "node"
    assert detect(DictRepo({"README.md": "x"})) is None


# ---- Dockerfile generation ---------------------------------------------------------------
def test_node_dockerfile_non_root_and_secret_mount():
    df = render_dockerfile(BuildSpec("node", "npm ci && npm run build", "npm start", port=10000))
    assert "USER rover" in df and "--mount=type=secret,id=rover_env" in df
    assert 'CMD ["/bin/sh", "-c", "npm start"]' in df
    assert df.index("USER rover") < df.index("RUN --mount")  # build runs unprivileged


def test_commands_cannot_inject_instructions():
    with pytest.raises(BuildSpecError):
        render_dockerfile(BuildSpec("node", "npm ci\nCOPY /etc/shadow /x"))
    df = render_dockerfile(BuildSpec("python", 'pip install -r r.txt; echo "quoted"', "python app.py"))
    assert '\\"quoted\\"' in df  # JSON-escaped in exec form


def test_no_static_runtime_and_publish_dir_guard():
    with pytest.raises(BuildSpecError):
        render_dockerfile(BuildSpec("static", "npm run build", publish_directory="dist"))
    assert spa_start_command("dist") == "node .rover/spa-server.mjs dist"
    with pytest.raises(BuildSpecError):
        spa_start_command("../secrets")


def test_build_env_file_quoting():
    out = env_file_for_build({"A": "it's", "BAD-KEY": "x", "B": "$(rm -rf /)"})
    assert "export A='it'\"'\"'s'" in out and "BAD-KEY" not in out and "export B='$(rm -rf /)'" in out


# ---- security profile -------------------------------------------------------------------
def test_hardening_args():
    args = HardeningProfile(limits=ResourceLimits(memory_mb=512, cpu_millicores=500), network="rover-net-x").run_args()
    for expected in ("--cap-drop=ALL", "--security-opt=no-new-privileges:true", "--memory=512m", "--cpus=0.500",
                     "--pids-limit=256", "--read-only", "--user=10001:10001", "--network=rover-net-x"):
        assert expected in args
    assert not any(a.startswith("--privileged") or a.startswith("--cap-add") for a in args)


def test_sandboxed_runtime_flag():
    assert "--runtime=runsc" in HardeningProfile(oci_runtime="runsc").run_args()


@pytest.mark.parametrize("bad", ["--privileged", "--cap-add=SYS_ADMIN", "-v=/var/run/docker.sock:/s",
                                 "--network=host", "--pid=host"])
def test_assert_safe_blocks_dangerous_flags(bad):
    with pytest.raises(ValueError):
        assert_safe(["docker", "run", bad, "img"])


# ---- URL validation ----------------------------------------------------------------------
@pytest.mark.parametrize("url", ["http://github.com/a/b", "https://10.0.0.1/a/b", "https://localhost/a/b",
                                 "https://github.com/a", "https://u:p@github.com/a/b", "https://github.com/a/b?x=1",
                                 "https://evil.com/a/b", "ssh://git@github.com/a/b"])
def test_unsafe_urls(url):
    with pytest.raises(UnsafeURLError):
        validate_git_url(url, ["github.com"], resolve=False)


def test_safe_url_normalized():
    assert validate_git_url("https://github.com/acme/api/", ["github.com"], resolve=False) == (
        "https://github.com/acme/api.git", "acme/api")


# ---- routing -----------------------------------------------------------------------------
def test_generated_hostname_and_route_config():
    assert generated_hostname("api", "onrover.com") == "api.onrover.com"
    cfg = dynamic_config("api", ["api.onrover.com", "app.example.com"], "http://rover-svc-api-1:10000",
                         tls=True, cert_resolver="le")
    assert "Host(`api.onrover.com`) || Host(`app.example.com`)" in cfg
    assert "certResolver: le" in cfg and "entryPoints: [websecure]" in cfg
    assert 'url: "http://rover-svc-api-1:10000"' in cfg
    assert "redirectScheme:" in cfg and "scheme: https" in cfg  # HTTP is redirected when TLS is on
    assert "redirectScheme" not in dynamic_config("api", ["api.onrover.com"], "http://a:1", tls=False)


def test_route_config_rejects_injection():
    with pytest.raises(ValueError):
        dynamic_config("api", ["evil.com`) || Host(`x"], "http://a:1")
    with pytest.raises(ValueError):
        dynamic_config("api", ["a.example.com"], "http://169.254.169.254/latest")
    labels = router_labels("api", ["api.onrover.com"], 8080, "net")
    assert labels["traefik.http.services.svc-api.loadbalancer.server.port"] == "8080"


# ---- docker engine (fake runner) ---------------------------------------------------------
class FakeRunner:
    def __init__(self):
        self.calls = []

    def run(self, args, **kw):
        self.calls.append(args)
        if args[1] == "run":
            return CommandResult(0, "abc123")
        return CommandResult(0, "")


def test_run_container_uses_env_file_and_hardening():
    runner = FakeRunner()
    DockerEngine(runner).run_container(name="rover-svc-api-1", image_ref="rover/api:1",
                                       env={"SECRET": "hunter2"}, service_slug="api",
                                       profile=HardeningProfile(network="rover-net-api"), on_line=print)
    args = runner.calls[0]
    assert "--env-file" in args and "hunter2" not in " ".join(args)  # secrets not on the command line
    assert "--cap-drop=ALL" in args and "--read-only" in args


def test_parse_stats():
    s = parse_stats(json.dumps({"CPUPerc": "12.5%", "MemUsage": "100MiB / 512MiB", "NetIO": "1.5kB / 2MB"}))
    assert s.cpu_percent == 12.5 and s.memory_bytes == 100 * 1024**2 and s.memory_limit_bytes == 512 * 1024**2
    assert s.net_rx_bytes == 1500 and s.net_tx_bytes == 2_000_000


def test_customer_networks_get_rvr_bridge_names_for_the_egress_firewall():
    """scripts/harden-worker-host.sh matches -i rvr+; every new customer network must use that prefix."""
    from rover_engine.orchestration.docker_runtime import bridge_name

    class Missing(FakeRunner):
        def run(self, args, **kw):
            self.calls.append(args)
            return CommandResult(1 if args[2] == "inspect" else 0, "")

    runner = Missing()
    DockerEngine(runner).ensure_network("rover-net-some-very-long-service-slug-name", [])
    create = next(c for c in runner.calls if c[2] == "create")
    opt = create[create.index("-o") + 1]
    name = opt.split("=", 1)[1]
    assert opt.startswith("com.docker.network.bridge.name=rvr")
    assert len(name) <= 15 and name == bridge_name("rover-net-some-very-long-service-slug-name")
    assert bridge_name("rover-net-a") != bridge_name("rover-net-b")


def test_containers_run_with_an_init_process_for_graceful_shutdown():
    """Audit F11: without --init, `npm start` as PID 1 ignored SIGTERM and every stop ended in SIGKILL."""
    assert "--init" in HardeningProfile().run_args()


def test_bun_projects_get_bun_installed():
    """Audit F10: bun was detected but the node image has no bun, so builds failed with exit 127."""
    df = render_dockerfile(BuildSpec(runtime="node", build_command="bun install --frozen-lockfile",
                                     start_command="bun run start"))
    assert "npm install -g --no-fund --no-audit bun@1" in df
    assert df.index("bun@1") < df.index("COPY --chown")  # cached layer before the source
    plain = render_dockerfile(BuildSpec(runtime="node", build_command="npm ci", start_command="npm start"))
    assert "bun@1" not in plain


def test_node_cache_dirs_are_owned_by_the_build_user():
    """Audit F16: root-owned ~/.cache (created by BuildKit for cache mounts) broke corepack-managed pnpm."""
    df = render_dockerfile(BuildSpec(runtime="node", build_command="pnpm install --frozen-lockfile",
                                     start_command="pnpm start", package_manager="pnpm@9.15.0", cache_key="org1"))
    setup = next(line for line in df.splitlines() if line.startswith("RUN groupadd"))
    assert "chown -R rover:rover /home/rover/.cache" in setup
    assert df.index("chown -R rover:rover /home/rover/.cache") < df.index("--mount=type=cache")


def test_builds_run_on_the_limited_builder_behind_the_egress_firewall():
    """With a builder configured, builds go to a docker-container BuildKit capped in memory/CPU whose
    network is an rvr bridge (so the host egress firewall covers RUN steps), and the image is loaded."""
    from rover_engine.orchestration.docker_runtime import BUILD_NETWORK, bridge_name

    class Fresh(FakeRunner):  # nothing exists yet: no builder, no network
        def run(self, args, **kw):
            self.calls.append(args)
            missing = args[1:3] == ["buildx", "inspect"] or args[1:3] == ["network", "inspect"]
            return CommandResult(1 if missing else 0, "")

    runner = Fresh()
    eng = DockerEngine(runner, builder="rover-builder", builder_memory="3g", builder_cpus=1.5)
    eng.build_image("/ctx", "Dockerfile", "rover/api:1", on_line=print, build_env_file=None, timeout=60)
    net = next(c for c in runner.calls if c[1:3] == ["network", "create"])
    assert f"com.docker.network.bridge.name={bridge_name(BUILD_NETWORK)}" in net
    create = next(c for c in runner.calls if c[1:3] == ["buildx", "create"])
    opts = create[create.index("--driver-opt") + 1]
    assert "docker-container" in create and f"network={BUILD_NETWORK}" in opts
    assert "memory=3g" in opts and "memory-swap=3g" in opts and "cpu-quota=150000" in opts
    build = runner.calls[-1]
    assert build[1:5] == ["buildx", "build", "--builder", "rover-builder"] and "--load" in build

    eng.prune_build_cache()
    assert runner.calls[-1][1:5] == ["buildx", "prune", "--builder", "rover-builder"]


def test_existing_builder_is_reused_and_default_builder_is_unchanged():
    runner = FakeRunner()  # every inspect succeeds: the builder exists
    DockerEngine(runner, builder="rover-builder").build_image("/ctx", "Dockerfile", "rover/api:1", on_line=print,
                                                              build_env_file=None, timeout=60)
    assert not any(c[1:3] == ["buildx", "create"] for c in runner.calls)
    runner = FakeRunner()
    DockerEngine(runner).build_image("/ctx", "Dockerfile", "rover/api:1", on_line=print, build_env_file=None,
                                     timeout=60)
    assert runner.calls == [runner.calls[0]] and runner.calls[0][1] == "build"


def test_platform_redirects_send_www_to_the_dashboard_and_reject_bad_input():
    import pytest
    import yaml

    from rover_engine.routing.traefik import redirect_config

    cfg = yaml.safe_load(redirect_config({"WWW.example.com": "https://rover.example.com/"}))
    router = cfg["http"]["routers"]["platform-redirect-0"]
    mw = cfg["http"]["middlewares"]["platform-redirect-0"]["redirectRegex"]
    assert router["rule"] == "Host(`www.example.com`)" and router["service"] == "noop@internal"
    assert mw["replacement"] == "https://rover.example.com${1}" and mw["permanent"] is True
    for bad in ({"www.example.com": "javascript:alert(1)"}, {"www.example.com": "https://x.com/\"\n  evil: 1"},
                {"bad host`)": "https://rover.example.com"}):
        with pytest.raises(ValueError):
            redirect_config(bad)


def test_builds_go_through_the_password_protected_registry_and_pull_only_new_layers(tmp_path, monkeypatch):
    """The builder pushes to a private registry on the build network; the daemon pulls from it (only the
    layers it lacks) instead of receiving the whole image as a tarball on every build."""
    import bcrypt

    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path))

    class Fresh(FakeRunner):  # builder exists; registry container does not yet
        def run(self, args, **kw):
            self.calls.append(args)
            if args[1] == "inspect" and args[-1] == "rover-registry":
                return CommandResult(1, "")
            return CommandResult(0, "")

    runner = Fresh()
    dummy = "-".join(("test", "only", "value"))  # not a credential: the engine is fed a made-up value
    eng = DockerEngine(runner, builder="rover-builder", registry="rover-registry", registry_port=5055,
                       registry_password=dummy)
    eng.build_image("/ctx", "Dockerfile", "rover/api:abc123", on_line=print, build_env_file=None, timeout=600)
    run = next(c for c in runner.calls if c[1] == "run")
    assert "127.0.0.1:5055:5000" in run and "REGISTRY_AUTH=htpasswd" in run and "rover-build" in run
    entry = next(a for a in run if a.startswith("HTPASSWD=rover:"))
    assert bcrypt.checkpw(dummy.encode(), entry.split(":", 1)[1].encode())  # stored hashed, never in clear
    build = next(c for c in runner.calls if c[1:3] == ["buildx", "build"])
    assert "--load" not in build and "-t" not in build  # a -t name would be pushed to Docker Hub too
    assert "type=image,name=rover-registry:5000/rover/api:abc123,push=true,registry.insecure=true" in build
    after = runner.calls[runner.calls.index(build) + 1:]
    assert after[0][1:] == ["pull", "-q", "localhost:5055/rover/api:abc123"]
    assert after[1][1:] == ["tag", "localhost:5055/rover/api:abc123", "rover/api:abc123"]
    assert after[2][1:] == ["rmi", "localhost:5055/rover/api:abc123"]
    assert after[3][1:3] == ["exec", "rover-registry"] and "abc123" in after[3]  # older tags dropped
    auths = json.loads((tmp_path / "config.json").read_text())["auths"]
    assert set(auths) == {"rover-registry:5000", "localhost:5055"}


def test_registry_made_with_another_password_is_recreated(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path))

    class Old(FakeRunner):
        def run(self, args, **kw):
            self.calls.append(args)
            if args[1] == "inspect" and args[-1] == "rover-registry":
                return CommandResult(0, "true 0123456789abcdef")
            return CommandResult(0, "")

    runner = Old()
    assert DockerEngine(runner, builder="b", registry="rover-registry",
                        registry_password="-".join(("another", "value"))).ensure_registry()
    assert ["docker", "rm", "-f", "rover-registry"] in runner.calls
    assert any(c[1] == "run" for c in runner.calls)


def test_without_a_registry_password_builds_load_the_image_as_before():
    runner = FakeRunner()
    eng = DockerEngine(runner, builder="rover-builder", registry="rover-registry", registry_password="")
    eng.build_image("/ctx", "Dockerfile", "rover/api:1", on_line=print, build_env_file=None, timeout=60)
    assert "--load" in next(c for c in runner.calls if c[1:3] == ["buildx", "build"])
