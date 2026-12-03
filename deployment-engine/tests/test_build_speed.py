"""Faster, more reliable Node builds: pinned package manager, per-organization download caches."""
import json

import pytest

from rover_engine.builders.dockerfile_gen import BuildSpec, BuildSpecError, render_dockerfile
from rover_engine.runtimes.detect import DirectoryRepo, detect_for_runtime, pinned_package_manager


def _repo(tmp_path, files: dict[str, str]) -> DirectoryRepo:
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return DirectoryRepo(str(tmp_path))


NEXT_PKG = json.dumps({"scripts": {"build": "next build", "start": "next start"}, "dependencies": {"next": "16"}})


def test_pnpm_pinned_from_lockfile_unless_project_pins(tmp_path):
    assert pinned_package_manager(_repo(tmp_path, {"package.json": "{}", "pnpm-lock.yaml": "lockfileVersion: '9.0'\n"})) == "pnpm@10"
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: '6.0'\n", encoding="utf-8")
    assert pinned_package_manager(DirectoryRepo(str(tmp_path))) == "pnpm@8"
    (tmp_path / "package.json").write_text(json.dumps({"packageManager": "pnpm@9.1.0"}), encoding="utf-8")
    assert pinned_package_manager(DirectoryRepo(str(tmp_path))) is None  # corepack honours the project's pin


def test_node_dockerfile_caches_toolchain_and_downloads_per_org():
    df = render_dockerfile(BuildSpec(runtime="node", build_command="pnpm install --frozen-lockfile && pnpm run build",
                                     start_command="pnpm start", package_manager="pnpm@10", cache_key="org_1"))
    lines = df.splitlines()
    pin = lines.index("RUN npm install -g --force --no-fund --no-audit pnpm@10")
    assert pin < next(i for i, l in enumerate(lines) if l.startswith("COPY"))  # cached layer, before the source
    assert "id=rover-org_1-pnpm,target=/home/rover/.local/share/pnpm/store,uid=10001" in df
    build = next(i for i, l in enumerate(lines) if "pnpm run build" in l)
    assert lines.index("ENV NODE_ENV=production") > build  # devDependencies are installed for the build
    assert "chown rover:rover /app" in df  # the build user can write the workdir


def test_no_cache_key_no_shared_cache_and_pin_is_validated():
    df = render_dockerfile(BuildSpec(runtime="static", build_command="npm ci && npm run build", publish_directory="dist"))
    assert "type=cache" not in df
    with pytest.raises(BuildSpecError):
        render_dockerfile(BuildSpec(runtime="node", package_manager="pnpm@10; curl evil"))


def test_server_rendered_next_cannot_be_a_static_site(tmp_path):
    repo = _repo(tmp_path, {"package.json": NEXT_PKG, "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
                            "next.config.mjs": "export default { images: { unoptimized: true } }"})
    d = detect_for_runtime(repo, "static")
    assert d.supported is False and "Node (web service)" in d.notes[0]
    (tmp_path / "next.config.mjs").write_text("export default { output: 'export' }", encoding="utf-8")
    d = detect_for_runtime(DirectoryRepo(str(tmp_path)), "static")
    assert d.supported and d.publish_directory == "out"


def test_build_env_secret_readable_by_non_root_build_user():
    for runtime in ("node", "python"):
        df = render_dockerfile(BuildSpec(runtime=runtime, build_command="true", start_command="x"))
        assert "--mount=type=secret,id=rover_env,required=false,uid=10001,gid=10001,mode=0400" in df, runtime
    static = render_dockerfile(BuildSpec(runtime="static", build_command="npm run build", publish_directory="dist"))
    assert "id=rover_env,required=false " in static  # root build stage: default root-only mount is fine
