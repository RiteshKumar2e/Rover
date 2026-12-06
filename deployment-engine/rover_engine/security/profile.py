"""Hardening profile applied to every customer container.

Plain Docker containers share the host kernel and are NOT a sufficient boundary for
hostile code on their own. Production must additionally run customer workloads under a
sandboxed OCI runtime (gVisor `runsc`, Kata Containers) or microVMs (Firecracker), on hosts
dedicated to the runtime plane. Set ROVER_OCI_RUNTIME to enable a sandboxed runtime.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ResourceLimits:
    memory_mb: int = 512
    cpu_millicores: int = 500
    pids: int = 256
    tmpfs_mb: int = 64


@dataclass
class HardeningProfile:
    limits: ResourceLimits = field(default_factory=ResourceLimits)
    user: str = "10001:10001"
    read_only_rootfs: bool = True
    network: str = "rover-apps"
    oci_runtime: str | None = None  # e.g. "runsc" for gVisor
    # Writable scratch space when the root filesystem is read-only.
    tmpfs_paths: tuple[str, ...] = ("/tmp",)

    def run_args(self) -> list[str]:
        lim = self.limits
        args = [
            # A tiny init (tini) as PID 1: forwards SIGTERM to the app and reaps zombies. Without it `npm start`
            # / `sh -c` as PID 1 ignored SIGTERM, so every stop waited 10 s and ended in SIGKILL (measured:
            # 12.5 s, exit 137 -> 1.6 s, exit 143), dropping in-flight requests on every redeploy.
            "--init",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--memory={lim.memory_mb}m",
            f"--memory-swap={lim.memory_mb}m",  # no swap beyond the memory limit
            f"--cpus={lim.cpu_millicores / 1000:.3f}",
            f"--pids-limit={lim.pids}",
            f"--user={self.user}",
            f"--network={self.network}",
            "--ulimit=nofile=4096:8192",
            "--log-driver=json-file",
            "--log-opt=max-size=10m",
            "--log-opt=max-file=3",
            "--restart=on-failure:5",
        ]
        if self.read_only_rootfs:
            args.append("--read-only")
            for path in self.tmpfs_paths:
                args.append(f"--tmpfs={path}:rw,noexec,nosuid,size={lim.tmpfs_mb}m")
        if self.oci_runtime:
            args.append(f"--runtime={self.oci_runtime}")
        return args


FORBIDDEN_RUN_FLAGS = ("--privileged", "--cap-add", "/var/run/docker.sock", "--pid=host", "--network=host",
                       "--ipc=host", "--userns=host", "--device")


def assert_safe(args: list[str]) -> None:
    """Defense in depth: refuse any argument list that weakens isolation."""
    joined = " ".join(args)
    for flag in FORBIDDEN_RUN_FLAGS:
        if flag in joined:
            raise ValueError(f"Refusing to start container with forbidden option: {flag}")
