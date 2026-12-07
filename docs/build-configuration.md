# Build configuration

When you pick a GitHub repository, Rover inspects it and suggests where the app lives and how to
build and start it. Rover only **reads** files to do this; it never runs code from the repository
outside the isolated build plane.

## What Rover inspects
`GET /api/github/installations/{id}/inspect?repo=owner/name&branch=main[&commit_sha=][&root=][&runtime=]`

1. Resolves the branch head (or the commit you chose) to a SHA.
2. Reads the file tree (one GitHub API call) and up to 60 small manifest files (≤ 200 KB each,
   256 KB total) from the folders that look like apps.
3. Runs the detectors on every candidate folder and ranks them.

Results are cached in `repo_inspections` per **(repository, commit)**. A commit never changes, so a
cached result is always valid for it; a new push gets a new SHA and a fresh inspection.

## Candidate folders (monorepos)
A folder is a candidate when it has a manifest (`package.json`, `requirements.txt`, `pyproject.toml`,
`Pipfile`, `go.mod`, `Cargo.toml`, `pom.xml`, `build.gradle[.kts]`, `Dockerfile`, `index.html`, …),
at most three levels deep. Dependency, build-output, test, docs and example folders are skipped.

Ranking favours the repository root, high confidence, a start command, a known framework and
conventional app folders (`apps/*`, `services/*`, `api`, `web`, …). It ranks down shared-library
folders (`packages/*`, `libs/*`) and a workspace root that has no start command of its own.
pnpm, npm workspaces, Turborepo, Nx and Lerna are recognised. Workspace members inherit the
workspace's package manager. When the Root directory is a workspace member (for example `apps/web`
next to `pnpm-workspace.yaml`), Rover builds from the workspace root: dependencies are installed there
from the root lockfile (so `workspace:` packages resolve), then the build and the running app use the
member folder.

## Detection
Each suggestion lists its **evidence** (the files it was based on), a **confidence**
(`high` / `medium` / `low`) and notes.

| Runtime | Evidence | Build | Start |
|---|---|---|---|
| Node.js | `package.json` + lockfile (`package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock[b]`) or `packageManager` | `<pm> install` (frozen when a lockfile exists) + `build` script | `start` script, `main`, or `server.js`/`index.js` |

**Node.js dependency install.** If the build command does not install dependencies itself (for example
just `npm run build`, or empty), Rover runs the lockfile's install first as its own step: `npm ci`,
`pnpm install --frozen-lockfile`, `yarn install --frozen-lockfile` / `--immutable`, or
`bun install --frozen-lockfile` (`<pm> install` without a lockfile). That step always includes
devDependencies, even when `NODE_ENV=production` is set as a build variable, because build tools
(`next`, `vite`, `typescript`) usually live there. A build command that installs on its own is run
unchanged. A build script that calls a tool its package.json never declares (for example `next build`
without `next`) fails before the image build with the package to add.
| Static | Vite, CRA, Angular, Astro, SvelteKit, Vue CLI, Parcel without a server, or a plain `index.html` | build script | served by nginx from the publish directory |
| Python | `requirements.txt`, `uv.lock`, `poetry.lock`, `Pipfile`, `pyproject.toml` | pip / uv export / poetry export / pipenv | FastAPI → uvicorn, Flask → gunicorn, Django → gunicorn `<settings>.wsgi` (the app object is found in the code) |
| Go | `go.mod` (+ `main.go` at root or `cmd/*`) | `go build -o /app/server <pkg>` | `/app/server` |
| Rust | `Cargo.toml` (`[[bin]]` or package name) | `cargo build --release` | `/app/<binary>` |
| Java | `pom.xml` (Maven, `mvnw`) or `build.gradle[.kts]` (Gradle, `gradlew`) | `mvn -B -DskipTests package` / `gradle build -x test` | `java -jar <jar>` (Spring Boot gets `-Dserver.port=$PORT`) |
| Docker | `Dockerfile` (wins over everything) | the Dockerfile | its `CMD`; `EXPOSE` sets the port |

Ruby, PHP, Elixir and .NET are **detected but not built natively**. Rover says so and asks for
a Dockerfile; it never shows them as supported.

Go, Rust and Java images are two-stage: the toolchain image compiles, and a slim runtime image
(`debian:bookworm-slim` or `eclipse-temurin:<v>-jre`) runs the result as a non-root user. They are
verified with real Docker builds by `deployment-engine/scripts/smoke_runtimes.py`.

## Your overrides always win
`service_configurations` stores:

| Column | Meaning |
|---|---|
| `overridden_fields` | fields you set yourself (`runtime`, `root_directory`, `build_command`, `start_command`, `publish_directory`, `port`) |
| `detection` | the latest suggestion for the service's folder (runtime, commands, evidence, confidence, notes) |
| `detected_commit_sha`, `detected_at` | which commit it came from, and when |

Rules (implemented in `rover_engine/runtimes/resolve.py`):
- An **overridden** field is used exactly as saved, even when empty. Detection never changes it.
- A field you did **not** override follows the newest suggestion, but only when it is empty or
  still equal to the previous suggestion (i.e. Rover filled it in). Values typed before overrides
  were tracked are kept.
- To take a suggestion for an overridden field, use **Use suggestion** (service settings →
  Build configuration), which calls `POST /api/services/{id}/config/apply-suggestion`.

In the UI, editing a field marks it as yours. Choosing a different folder refreshes the suggestions
for every field you have not typed.

## When suggestions refresh
- **Every build:** the worker detects on the checked-out commit, logs what it found (evidence,
  confidence, notes), applies the rules above, and saves the new suggestion.
- **Every push to a service without auto-deploy:** the webhook refreshes the suggestion in the
  background. Saved settings are not touched; you see the difference in settings.

## Errors you may see
- *Folder 'x' does not exist in this commit*: the root directory is wrong.
- *No go project files found in 'x'*: the runtime you chose doesn't match the folder.
- *Start command is required for this runtime*: Go, Rust and Java need one.
- *Ruby is detected but Rover cannot build it natively yet; add a Dockerfile*.
