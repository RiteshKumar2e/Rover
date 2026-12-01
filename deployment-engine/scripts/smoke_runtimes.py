"""Real-Docker smoke test for generated runtimes.

For each fixture: detect -> render Dockerfile -> docker build -> docker run -> HTTP GET.
Needs a local Docker daemon and network access to pull base images. Not part of the unit suite.

    python scripts/smoke_runtimes.py [go rust java-maven java-gradle ...]
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rover_engine.builders.dockerfile_gen import BuildSpec, render_dockerfile  # noqa: E402
from rover_engine.runtimes.detect import DirectoryRepo, detect  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
PORT = 10000


def run(name: str) -> bool:
    src = FIXTURES / name
    d = detect(DirectoryRepo(src))
    assert d, f"{name}: nothing detected"
    print(f"[{name}] detected {d.runtime} build={d.build_command!r} start={d.start_command!r}")
    spec = BuildSpec(runtime=d.runtime, build_command=d.build_command, start_command=d.start_command,
                     publish_directory=d.publish_directory, language_version=d.language_version, port=PORT)
    with tempfile.TemporaryDirectory() as tmp:
        ctx = Path(tmp) / "src"
        shutil.copytree(src, ctx)
        (Path(tmp) / "Dockerfile.rover").write_text(render_dockerfile(spec), encoding="utf-8")
        tag = f"rover-smoke-{name}:latest"
        b = subprocess.run(["docker", "build", "-q", "-f", str(Path(tmp) / "Dockerfile.rover"), "-t", tag, str(ctx)],
                           capture_output=True, text=True)
        if b.returncode:
            print(b.stderr[-3000:])
            return False
    cid = subprocess.run(["docker", "run", "-d", "--rm", "-p", f"127.0.0.1::{PORT}", "-e", f"PORT={PORT}", tag],
                         capture_output=True, text=True, check=True).stdout.strip()
    try:
        host_port = subprocess.run(["docker", "port", cid, str(PORT)], capture_output=True, text=True,
                                   check=True).stdout.split(":")[-1].strip()
        for _ in range(60):
            try:
                body = urllib.request.urlopen(f"http://127.0.0.1:{host_port}/", timeout=2).read().decode()
                print(f"[{name}] HTTP 200: {body!r}")
                return True
            except OSError:
                time.sleep(1)
        print(subprocess.run(["docker", "logs", cid], capture_output=True, text=True).stdout[-2000:])
        return False
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True)


if __name__ == "__main__":
    names = sys.argv[1:] or ["go", "rust", "java-maven", "java-gradle"]
    results = {n: run(n) for n in names}
    print(results)
    sys.exit(0 if all(results.values()) else 1)
