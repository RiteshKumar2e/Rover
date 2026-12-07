"""Docker-based build and runtime operations (build plane + runtime plane).

This module runs on worker hosts that own a Docker daemon. The control-plane API never
imports it and never has access to the Docker socket.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass

from rover_engine.orchestration.runner import CommandResult, LineSink, Runner
from rover_engine.security.profile import HardeningProfile, assert_safe

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}$")


def container_name(service_slug: str) -> str:
    return f"rover-svc-{service_slug}"


BRIDGE_PREFIX = "rvr"


def bridge_name(network: str) -> str:
    """Host interface name for a customer network: ``rvr`` + 12 hex chars (Linux limit is 15)."""
    return BRIDGE_PREFIX + hashlib.sha1(network.encode(), usedforsecurity=False).hexdigest()[:12]


@dataclass
class ContainerStats:
    cpu_percent: float | None
    memory_bytes: int | None
    memory_limit_bytes: int | None
    net_rx_bytes: int | None
    net_tx_bytes: int | None


_UNITS = {"b": 1, "kb": 1000, "kib": 1024, "mb": 1000**2, "mib": 1024**2, "gb": 1000**3, "gib": 1024**3}


def _parse_size(s: str) -> int | None:
    m = re.match(r"\s*([\d.]+)\s*([a-zA-Z]+)", s)
    if not m:
        return None
    return int(float(m.group(1)) * _UNITS.get(m.group(2).lower(), 1))


def parse_stats(line: str) -> ContainerStats:
    d = json.loads(line)
    cpu = float(d.get("CPUPerc", "0").rstrip("%") or 0)
    mem_used, _, mem_lim = d.get("MemUsage", "").partition("/")
    rx, _, tx = d.get("NetIO", "").partition("/")
    return ContainerStats(cpu, _parse_size(mem_used), _parse_size(mem_lim), _parse_size(rx), _parse_size(tx))


BUILD_NETWORK = "rover-build"
REGISTRY_IMAGE = "registry:2"


class DockerEngine:
    def __init__(self, runner: Runner, docker_bin: str = "docker", *, builder: str | None = None,
                 builder_memory: str = "3g", builder_cpus: float = 2.0, registry: str | None = None,
                 registry_port: int = 5055, registry_password: str = ""):
        self.runner = runner
        # A private registry on the build network: the builder pushes the image there and the daemon
        # pulls it, so only new layers move (a --load sends the whole image as one tarball every time).
        # Password-protected because build steps share the builder's network: no build can read another
        # tenant's image. Without it (or when it is down) builds fall back to --load.
        self.registry = registry if builder else None
        self.registry_port = registry_port
        self.registry_password = registry_password
        self._registry_ready = False
        self.docker = docker_bin
        # A dedicated BuildKit builder (docker-container driver) caps a build's memory and CPU, and its
        # network is an rvr bridge, so the host egress firewall applies to RUN steps too. Without it,
        # builds use the daemon's builder: no limits, and RUN steps can reach the host's services.
        self.builder = builder
        self.builder_memory = builder_memory
        self.builder_cpus = builder_cpus

    # ---- build plane -------------------------------------------------------------
    def ensure_builder(self) -> None:
        """Create the limited builder if this CLI does not know it. Idempotent; buildx reuses the
        builder's container (and its cache) when the worker's CLI config was lost on a restart."""
        if not self.builder:
            return
        if self.runner.run([self.docker, "buildx", "inspect", self.builder], timeout=60, capture=True).returncode == 0:
            return
        self.ensure_network(BUILD_NETWORK, attach=[])
        quota = int(self.builder_cpus * 100_000)
        opts = (f"network={BUILD_NETWORK},memory={self.builder_memory},memory-swap={self.builder_memory},"
                f"cpu-period=100000,cpu-quota={quota}")
        res = self.runner.run([self.docker, "buildx", "create", "--name", self.builder, "--driver",
                               "docker-container", "--driver-opt", opts], timeout=120, capture=True)
        if res.returncode != 0 and "existing instance" not in res.output:
            raise RuntimeError(f"Could not create build builder {self.builder}: {res.output}")

    REGISTRY_USER = "rover"

    def _registry_auth_config(self) -> None:
        """Credentials for the push (buildx) and the pull (daemon), in this CLI's config only."""
        token = base64.b64encode(f"{self.REGISTRY_USER}:{self.registry_password}".encode()).decode()
        path = os.path.join(os.environ.get("DOCKER_CONFIG") or os.path.expanduser("~/.docker"), "config.json")
        try:
            with open(path, encoding="utf-8") as fh:
                cfg = json.load(fh)
        except (OSError, ValueError):
            cfg = {}
        auths = cfg.setdefault("auths", {})
        for host in (f"{self.registry}:5000", f"localhost:{self.registry_port}"):
            auths[host] = {"auth": token}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)

    def ensure_registry(self) -> bool:
        """Start the build registry if needed. False (use --load) when it is not configured or fails."""
        if not self.registry or not self.registry_password:
            return False
        if self._registry_ready:
            return True
        try:
            import bcrypt
        except ImportError:
            return False
        fingerprint = hashlib.sha256(f"rover-registry:{self.registry_password}".encode()).hexdigest()[:16]
        state = self.runner.run([self.docker, "inspect", "--format",
                                 '{{.State.Running}} {{index .Config.Labels "rover.registry-key"}}', self.registry],
                                timeout=30, capture=True)
        running, _, key = state.output.strip().partition(" ") if state.returncode == 0 else ("", "", "")
        if state.returncode == 0 and key != fingerprint:
            # Created with another password (ROVER_SECRET_KEY changed): recreate it; the images volume stays.
            self.runner.run([self.docker, "rm", "-f", self.registry], timeout=60, capture=True)
            state = CommandResult(1, "")
        if state.returncode != 0:
            self.ensure_network(BUILD_NETWORK, attach=[])
            entry = bcrypt.hashpw(self.registry_password.encode(), bcrypt.gensalt()).decode()
            res = self.runner.run([
                self.docker, "run", "-d", "--name", self.registry, "--network", BUILD_NETWORK,
                "--restart", "unless-stopped", "--label", "rover.managed=true",
                "--label", f"rover.registry-key={fingerprint}",
                "-p", f"127.0.0.1:{self.registry_port}:5000", "-v", f"{self.registry}-data:/var/lib/registry",
                "-e", f"HTPASSWD={self.REGISTRY_USER}:{entry}", "-e", "REGISTRY_AUTH=htpasswd",
                "-e", "REGISTRY_AUTH_HTPASSWD_REALM=rover", "-e", "REGISTRY_AUTH_HTPASSWD_PATH=/tmp/htpasswd",
                "-e", "REGISTRY_STORAGE_DELETE_ENABLED=true", "--entrypoint", "/bin/sh", REGISTRY_IMAGE, "-c",
                'printf "%s\\n" "$HTPASSWD" > /tmp/htpasswd && exec /entrypoint.sh /etc/docker/registry/config.yml',
            ], timeout=300, capture=True)
            if res.returncode != 0:
                return False
        elif running != "true":
            if self.runner.run([self.docker, "start", self.registry], timeout=60, capture=True).returncode != 0:
                return False
        self._registry_auth_config()
        self._registry_ready = True
        return True

    def _drop_older_registry_tags(self, repository: str, keep_tag: str) -> None:
        """Keep one tag per service (its newest build, whose layers the next build reuses); the rest
        are freed by ``registry_gc``."""
        tags = f"/var/lib/registry/docker/registry/v2/repositories/{repository}/_manifests/tags"
        self.runner.run([self.docker, "exec", self.registry, "find", tags, "-mindepth", "1", "-maxdepth", "1",
                         "!", "-name", keep_tag, "-exec", "rm", "-rf", "{}", "+"], timeout=60, capture=True)

    def registry_gc(self) -> None:
        """Delete layers no tag uses. Run only while no build is pushing."""
        if self.registry:
            self.runner.run([self.docker, "exec", self.registry, "registry", "garbage-collect", "--delete-untagged",
                             "/etc/docker/registry/config.yml"], timeout=1800, capture=True)

    def build_image(self, context_dir: str, dockerfile: str, image_ref: str, *, on_line: LineSink,
                    build_env_file: str | None, timeout: float, should_cancel=None,
                    build_args: dict[str, str] | None = None, labels: dict[str, str] | None = None) -> None:
        if not _NAME_RE.match(image_ref.split("/")[-1].replace(":", "-")):
            raise ValueError("Invalid image reference")
        repository, _, tag = image_ref.rpartition(":")
        via_registry = False
        if self.builder:
            self.ensure_builder()
            via_registry = self.ensure_registry()
            args = [self.docker, "buildx", "build", "--builder", self.builder]
            if via_registry:
                args += ["--output", f"type=image,name={self.registry}:5000/{image_ref},push=true,"
                                     "registry.insecure=true"]
            else:
                args.append("--load")
        else:
            args = [self.docker, "build"]
        args += ["--progress=plain", "--pull", "-f", dockerfile, "--label", "rover.managed=true"]
        if not via_registry:  # with the registry the name is in --output; a -t name would be pushed too
            args += ["-t", image_ref]
        for k, v in (labels or {}).items():
            args += ["--label", f"{k}={v}"]
        for k, v in (build_args or {}).items():
            args += ["--build-arg", f"{k}={v}"]
        if build_env_file:
            args += ["--secret", f"id=rover_env,src={build_env_file}"]
        args.append(context_dir)
        env = {**os.environ, "DOCKER_BUILDKIT": "1"}
        started = time.monotonic()
        res = self.runner.run(args, on_line=on_line, timeout=timeout, should_cancel=should_cancel, env=env)
        if res.returncode != 0:
            raise RuntimeError(f"Image build failed (exit {res.returncode})")
        if via_registry:
            # The daemon fetches only the layers it does not have yet (base image, unchanged dependencies).
            local = f"localhost:{self.registry_port}/{image_ref}"
            remaining = max(60.0, timeout - (time.monotonic() - started))
            pulled = self.runner.run([self.docker, "pull", "-q", local], timeout=remaining, capture=True)
            if pulled.returncode != 0:
                raise RuntimeError(f"Could not fetch the built image from the build registry: {pulled.output.strip()}")
            self.runner.run([self.docker, "tag", local, image_ref], timeout=30, capture=True)
            self.runner.run([self.docker, "rmi", local], timeout=60, capture=True)  # drops only that name
            self._drop_older_registry_tags(repository, tag)

    # ---- runtime plane -----------------------------------------------------------
    def ensure_network(self, network: str, attach: list[str]) -> None:
        """One bridge network per service isolates tenants from each other. Only the proxy
        (and the health-checking worker) are attached; control-plane networks never are.

        The Linux bridge is named ``rvr<hash>`` (see ``bridge_name``) so one host firewall rule matching
        ``-i rvr+`` covers every customer network, including ones created after the rule was installed
        (scripts/harden-worker-host.sh)."""
        res = self.runner.run([self.docker, "network", "inspect", network], timeout=30, capture=True)
        if res.returncode != 0:
            created = self.runner.run([self.docker, "network", "create", "--driver", "bridge",
                                       "-o", f"com.docker.network.bridge.name={bridge_name(network)}",
                                       "--label", "rover.managed=true", network], timeout=30, capture=True)
            if created.returncode != 0 and "already exists" not in created.output:
                raise RuntimeError(f"Could not create network {network}: {created.output}")
        for container in attach:
            out = self.runner.run([self.docker, "network", "connect", network, container], timeout=30, capture=True)
            if out.returncode != 0 and "already exists" not in out.output and "endpoint with name" not in out.output:
                raise RuntimeError(f"Could not attach {container} to {network}: {out.output}")

    def remove_network(self, network: str, detach: list[str]) -> None:
        for container in detach:
            self.runner.run([self.docker, "network", "disconnect", "-f", network, container], timeout=30, capture=True)
        self.runner.run([self.docker, "network", "rm", network], timeout=30, capture=True)

    def run_container(self, *, name: str, image_ref: str, env: dict[str, str], service_slug: str,
                      profile: HardeningProfile, labels: dict[str, str] | None = None,
                      on_line: LineSink) -> str:
        labels = {**(labels or {}), "rover.managed": "true", "rover.service": service_slug}
        fd, env_path = tempfile.mkstemp(prefix="rover-env-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                for k, v in env.items():
                    if "\n" in v:
                        raise ValueError(f"Environment variable {k} contains a newline, which is not supported")
                    fh.write(f"{k}={v}\n")
            hardening = profile.run_args()
            args = [self.docker, "run", "-d", "--name", name, "--hostname", service_slug, "--env-file", env_path,
                    *hardening]
            for k, v in labels.items():
                args += ["--label", f"{k}={v}"]
            args.append(image_ref)
            assert_safe(args)
            res = self.runner.run(args, on_line=None, timeout=120, capture=True)
            if res.returncode != 0:
                on_line(res.output)
                raise RuntimeError("Container failed to start")
            return res.output.strip().splitlines()[-1]
        finally:
            try:
                os.remove(env_path)
            except OSError:
                pass

    def list_images(self, repository: str) -> list[str]:
        """Rover-built tags of one repository (e.g. rover/api), newest first."""
        res = self.runner.run([self.docker, "images", "--filter", "label=rover.managed=true",
                               "--format", "{{.Repository}}:{{.Tag}}", repository], timeout=30, capture=True)
        if res.returncode != 0:
            return []
        return [ln.strip() for ln in res.output.splitlines() if ln.strip() and not ln.strip().endswith(":<none>")]

    def remove_image(self, image_ref: str) -> bool:
        """``docker rmi`` without -f: Docker refuses to remove an image a container still uses."""
        return self.runner.run([self.docker, "rmi", image_ref], timeout=120, capture=True).returncode == 0

    def find_image(self, repository: str, label: str, value: str) -> str | None:
        """Newest Rover-built tag of ``repository`` carrying ``label=value``, or None."""
        res = self.runner.run([self.docker, "images", "--filter", "label=rover.managed=true",
                               "--filter", f"label={label}={value}",
                               "--format", "{{.Repository}}:{{.Tag}}", repository], timeout=30, capture=True)
        if res.returncode != 0:
            return None
        refs = [ln.strip() for ln in res.output.splitlines() if ln.strip() and not ln.strip().endswith(":<none>")]
        return refs[0] if refs else None

    def tag_image(self, source_ref: str, target_ref: str) -> bool:
        return self.runner.run([self.docker, "tag", source_ref, target_ref], timeout=30, capture=True).returncode == 0

    def image_exists(self, image_ref: str) -> bool:
        return self.runner.run([self.docker, "image", "inspect", "--format", "{{.Id}}", image_ref],
                               timeout=30, capture=True).returncode == 0

    def prune_build_cache(self, unused_for: str = "168h") -> None:
        cmd = ["buildx", "prune", "--builder", self.builder] if self.builder else ["builder", "prune"]
        self.runner.run([self.docker, *cmd, "-f", "--filter", f"until={unused_for}"], timeout=600, capture=True)

    def remove_container(self, name: str) -> None:
        self.runner.run([self.docker, "rm", "-f", name], timeout=60, capture=True)

    def stop_container(self, name: str) -> None:
        self.runner.run([self.docker, "stop", "-t", "10", name], timeout=60, capture=True)

    def start_container(self, name: str) -> bool:
        return self.runner.run([self.docker, "start", name], timeout=60, capture=True).returncode == 0

    def restart_container(self, name: str) -> bool:
        return self.runner.run([self.docker, "restart", "-t", "10", name], timeout=90, capture=True).returncode == 0

    def rename_container(self, old: str, new: str) -> None:
        self.runner.run([self.docker, "rename", old, new], timeout=30, capture=True)

    def inspect_state(self, name: str) -> dict | None:
        res = self.runner.run([self.docker, "inspect", "--format", "{{json .State}}|{{.RestartCount}}", name],
                              timeout=30, capture=True)
        if res.returncode != 0 or "|" not in res.output:
            return None
        state, _, restarts = res.output.strip().rpartition("|")
        data = json.loads(state)
        data["RestartCount"] = int(restarts or 0)
        return data

    def container_ip(self, name: str, network: str) -> str | None:
        fmt = "{{(index .NetworkSettings.Networks \"" + network + "\").IPAddress}}"
        res = self.runner.run([self.docker, "inspect", "--format", fmt, name], timeout=30, capture=True)
        ip = res.output.strip()
        return ip or None if res.returncode == 0 else None

    def stats(self, name: str) -> ContainerStats | None:
        res = self.runner.run([self.docker, "stats", "--no-stream", "--format", "{{json .}}", name],
                              timeout=30, capture=True)
        if res.returncode != 0 or not res.output.strip():
            return None
        return parse_stats(res.output.strip().splitlines()[-1])

    def logs_since(self, name: str, since: str | None, on_line: LineSink) -> None:
        args = [self.docker, "logs", "--timestamps"]
        if since:
            args += ["--since", since]
        else:
            args += ["--tail", "200"]
        args.append(name)
        self.runner.run(args, on_line=on_line, timeout=30)
