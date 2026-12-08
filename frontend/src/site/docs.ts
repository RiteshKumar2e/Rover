/** Documentation content. Each page is a list of blocks; `h` blocks build the on-page TOC. */
export type DocBlock =
  | { h: string } | { p: string } | { list: string[] } | { steps: string[] }
  | { code: string; lang: string; title?: string } | { note: string; tone?: 'info' | 'warning' }

export interface DocPage { slug: string; title: string; category: string; summary: string; body: DocBlock[] }

export const DOC_CATEGORIES = ['Getting started', 'Services', 'Framework guides', 'Configuration', 'Networking',
  'Operations', 'Databases', 'Administration', 'Troubleshooting'] as const

const PORT_SNIPPET = { code: "const port = process.env.PORT || 10000\napp.listen(port, '0.0.0.0')", lang: 'javascript' }

export const DOCS: DocPage[] = [
  // ---- Getting started ------------------------------------------------------------------
  { slug: 'introduction', title: 'Introduction', category: 'Getting started',
    summary: 'What Rover is and how it runs your code.',
    body: [
      { p: 'Rover builds applications from Git repositories and runs them as isolated containers on a URL. You manage projects, services, deploys, logs, environment variables and domains from the dashboard or the API.' },
      { h: 'Concepts' },
      { list: [
        'Workspace: your account’s organization. Plans, usage and members belong to it.',
        'Project: a group of related services, such as an API and its frontend.',
        'Service: one deployable unit with a repository, branch, build settings and a URL.',
        'Deploy: one build and release of a specific commit. Deploys are kept as history.',
      ] },
      { h: 'What you can deploy today' },
      { list: ['Web services in Node.js, Python (including Django), Go, Rust or Java, or anything with a Dockerfile', 'Front-end apps (React, Vite, Vue, Angular, Astro, plain HTML) served by Rover’s Node.js server; Next.js with next start'] },
      { note: 'Background workers, scheduled jobs and managed databases are planned and not yet available.' },
    ] },
  { slug: 'create-account', title: 'Create an account', category: 'Getting started',
    summary: 'Sign up, verify your email and find your workspace.',
    body: [
      { steps: [
        'Open the sign-up page and enter your email and a password (10+ characters, mixing letters with numbers or symbols).',
        'Rover creates a personal workspace for you on the free plan.',
        'Open the verification link sent to your email. Deploying is only possible for verified accounts.',
      ] },
      { note: 'Didn’t get the email? Use “Resend email” on the dashboard banner. Links expire after 48 hours.' },
    ] },
  { slug: 'connect-github', title: 'Connect GitHub', category: 'Getting started',
    summary: 'Install the Rover GitHub App for private repositories and auto-deploys.',
    body: [
      { p: 'Public repositories can be deployed by URL with no setup. To deploy private repositories, choose commits from a list, or deploy automatically on push, install the Rover GitHub App.' },
      { h: 'Install the app' },
      { steps: ['Go to Settings → GitHub and choose “Connect GitHub account”.', 'Pick the account and the repositories Rover may access.', 'You are sent back to Rover; the account appears under Settings → GitHub.'] },
      { h: 'Permissions' },
      { list: ['Contents: read, to clone code for builds', 'Metadata: read', 'Commit statuses: read and write, to report deploy results on commits'] },
      { note: 'If the dashboard says GitHub is not configured, the Rover installation you use has not registered a GitHub App yet. Public Git URLs still work.', tone: 'warning' },
    ] },
  { slug: 'getting-started', title: 'Deploy your first app', category: 'Getting started',
    summary: 'From repository to live URL in four steps.',
    body: [
      { steps: [
        'Dashboard → New service.',
        'Source: pick a GitHub repository, or paste a public URL like https://github.com/owner/repo and click Check repository. Choose a branch.',
        'Configure: keep Runtime on Auto-detect unless you know better. Make sure your app listens on $PORT.',
        'Review, then Create and deploy. The deploy step shows live progress and the build log.',
      ] },
      { h: 'Make your app listen on $PORT' },
      PORT_SNIPPET,
      { p: 'When the deploy reaches Live, open the URL shown on the service page: https://<service>.<platform domain>.' },
    ] },
  { slug: 'deploys', title: 'Understand deploys', category: 'Getting started',
    summary: 'States, triggers, cancellation and what happens on failure.',
    body: [
      { h: 'States' },
      { list: ['Queued: waiting for a build worker', 'Preparing: repository checkout', 'Building: image build', 'Deploying: container start and health check', 'Live: serving traffic', 'Failed, Cancelled, or Superseded (replaced by a newer deploy)'] },
      { h: 'Triggers' },
      { list: ['Manual deploy from the dashboard (latest commit or a chosen SHA)', 'Git push, when the service uses the GitHub App and auto-deploy is on', 'Redeploy of an earlier deploy’s commit', 'Rollback to an earlier successful deploy (no rebuild)'] },
      { h: 'Failure behaviour' },
      { p: 'If a deploy fails at any step, the previous live version keeps serving. The failed deploy keeps its logs and error message.' },
    ] },
  // ---- Services --------------------------------------------------------------------------
  { slug: 'web-services', title: 'Web services', category: 'Services',
    summary: 'Long-running HTTP services built from your repository.',
    body: [
      { h: 'Requirements' },
      { list: ['Listen on 0.0.0.0 and the port in $PORT (default 10000).', 'Respond to the health check path with a status below 500 within two minutes.', 'Only /tmp is writable; store data elsewhere.'] },
      { h: 'Resources' },
      { p: 'Memory, CPU and process limits come from your plan (free plan: 750 MB and 1 vCPU; Pro: 2.5 GB and 2 vCPU). One instance runs per service.' },
      { h: 'Actions' },
      { list: ['Manual deploy, redeploy and rollback', 'Restart (same version), Stop and Start', 'Delete: removes the container, routes and domains'] },
    ] },
  { slug: 'frontend-apps', title: 'Front-end apps', category: 'Services',
    summary: 'React, Vite and other single-page apps run as Node.js web services.',
    body: [
      { p: 'Every service on Rover is a running server. For projects built with Vite, Create React App, Vue, Angular or Astro that have no start script of their own, auto-detection picks the Node.js runtime and serves the build output with Rover’s production server.' },
      { list: ['Build command: e.g. npm ci && npm run build', 'Start command: node .rover/spa-server.mjs dist (dist is the build output)', 'Requests that don’t match a file return index.html, so client-side routes work', 'Hashed assets are cached for a year, HTML is always revalidated, text is gzip-compressed', 'The server listens on $PORT and shuts down cleanly on redeploys'] },
      { code: 'Runtime:        Node.js\nBuild command:  npm ci && npm run build\nStart command:  node .rover/spa-server.mjs dist', lang: 'text', title: 'Typical Vite settings' },
      { p: 'Rover adds the server file to the build; your repository gains no dependency. If your app has its own start script (Express, a preview server), Rover runs that instead.' },
    ] },
  { slug: 'docker', title: 'Docker deployments', category: 'Services',
    summary: 'Use your own Dockerfile for any language.',
    body: [
      { p: 'If a Dockerfile exists in the root directory, Rover builds it with BuildKit. The EXPOSE port is used unless you set one.' },
      { code: 'FROM golang:1.23 AS build\nWORKDIR /src\nCOPY . .\nRUN CGO_ENABLED=0 go build -o /app .\n\nFROM gcr.io/distroless/static\nCOPY --from=build /app /app\nUSER 10001\nEXPOSE 10000\nCMD ["/app"]', lang: 'dockerfile', title: 'Dockerfile' },
      { note: 'Containers run with a read-only filesystem, no Linux capabilities and a non-root user. Images that need to write outside /tmp or bind privileged ports will fail.', tone: 'warning' },
    ] },
  { slug: 'background-workers', title: 'Background workers', category: 'Services',
    summary: 'Planned: processes without a public URL.',
    body: [{ note: 'Background workers are planned and not available yet.' }, { p: 'For now, run consumers inside a web service and expose a small health endpoint so the service passes its health check.' }] },
  { slug: 'cron-jobs', title: 'Scheduled jobs', category: 'Services',
    summary: 'Planned: commands on a cron schedule.',
    body: [{ note: 'Scheduled jobs are planned and not available yet.' }, { p: 'Until then, call an authenticated endpoint on your web service from an external scheduler.' }] },
  // ---- Framework guides ----------------------------------------------------------------
  { slug: 'nodejs', title: 'Node.js (Express, Fastify, NestJS)', category: 'Framework guides',
    summary: 'Package manager, scripts and port binding.',
    body: [
      { p: 'Rover reads package.json. The package manager comes from the lockfile (pnpm, yarn, bun, else npm). The Node version comes from engines.node or .nvmrc (default 22).' },
      { code: '{\n  "engines": { "node": "22" },\n  "scripts": {\n    "build": "tsc",\n    "start": "node dist/server.js"\n  }\n}', lang: 'json', title: 'package.json' },
      PORT_SNIPPET,
    ] },
  { slug: 'react-vite', title: 'React and Vite', category: 'Framework guides',
    summary: 'Deploy a Vite single-page app as a Node.js web service.',
    body: [
      { code: 'Runtime:        Node.js (auto-detected)\nBuild command:  npm ci && npm run build\nStart command:  node .rover/spa-server.mjs dist', lang: 'text' },
      { p: 'Variables used by the build (VITE_*) must be set as environment variables before deploying; they are baked into the bundle and are public.' },
    ] },
  { slug: 'nextjs', title: 'Next.js', category: 'Framework guides',
    summary: 'Always a Node.js web service: next build, then next start.',
    body: [
      { p: 'Rover runs Next.js as a Node.js server. You do not need output: \'export\'; server rendering, API routes and middleware work as they do locally.' },
      { code: 'Runtime:        Node.js (auto-detected)\nBuild command:  npm ci && npm run build\nStart command:  npm start   (or next start when there is no start script)', lang: 'text' },
      { p: 'Next.js reads $PORT, which Rover sets. A project that does use output: \'export\' is served from out/ by Rover’s Node.js server.' },
      { h: 'Notes' },
      { p: 'Server rendering is the default. The container filesystem is read-only except /tmp and .next/cache, which Rover mounts writable (in memory) for the image-optimization and ISR cache; that cache starts empty on every deploy.' },
    ] },
  { slug: 'fastapi', title: 'Python and FastAPI', category: 'Framework guides',
    summary: 'Dependencies, version and the uvicorn start command.',
    body: [
      { p: 'Rover installs from requirements.txt, Pipfile or pyproject.toml. Set the Python version in .python-version (default 3.12).' },
      { code: 'uvicorn main:app --host 0.0.0.0 --port $PORT', lang: 'bash', title: 'Start command' },
      { code: 'from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get("/healthz")\ndef health():\n    return {"ok": True}', lang: 'python', title: 'main.py' },
    ] },
  { slug: 'flask', title: 'Flask', category: 'Framework guides',
    summary: 'Serve Flask with gunicorn.',
    body: [{ code: 'gunicorn app:app --bind 0.0.0.0:$PORT', lang: 'bash', title: 'Start command' },
      { p: 'gunicorn is installed automatically if your start command uses it and it is missing from your dependencies.' }] },
  { slug: 'django', title: 'Django', category: 'Framework guides',
    summary: 'WSGI start command, static files and allowed hosts.',
    body: [
      { code: 'python manage.py migrate --noinput && gunicorn mysite.wsgi:application --bind 0.0.0.0:$PORT', lang: 'bash', title: 'Start command' },
      { p: 'No config file is needed. Rover finds Django from manage.py, runs migrations before starting gunicorn, builds a front-end folder (frontend/, client/ …) with Node.js and runs collectstatic when STATIC_ROOT is set. Commands in railway.toml, railway.json, render.yaml or a Procfile are used instead when present.' },
      { list: ['Add your Rover hostname and custom domains to ALLOWED_HOSTS (Rover sets ROVER_EXTERNAL_HOSTNAME).', 'Serve static files with WhiteNoise.', 'Set SECRET_KEY (or the name your settings read) as a secret environment variable: Rover stops the deploy before the build when settings require a variable that is not set.', 'Point DATABASE_URL at PostgreSQL: the container filesystem is read-only, so a SQLite file cannot save data.'] },
    ] },
  { slug: 'go', title: 'Go', category: 'Framework guides',
    summary: 'Deploy Go with a Dockerfile.',
    body: [{ p: 'Go has no native detector; use the Dockerfile from the Docker deployments page and read the port from $PORT.' },
      { code: 'port := os.Getenv("PORT")\nif port == "" { port = "10000" }\nhttp.ListenAndServe("0.0.0.0:"+port, mux)', lang: 'go' }] },
  { slug: 'rust', title: 'Rust', category: 'Framework guides',
    summary: 'Deploy Rust with a multi-stage Dockerfile.',
    body: [{ code: 'FROM rust:1.83 AS build\nWORKDIR /src\nCOPY . .\nRUN cargo build --release\n\nFROM debian:bookworm-slim\nCOPY --from=build /src/target/release/app /usr/local/bin/app\nUSER 10001\nCMD ["app"]', lang: 'dockerfile', title: 'Dockerfile' },
      { p: 'Bind to 0.0.0.0 and the port from the PORT environment variable.' }] },
  // ---- Configuration -------------------------------------------------------------------
  { slug: 'build-and-start', title: 'Build, start and root directory', category: 'Configuration',
    summary: 'Commands, monorepos and what auto-detection fills in.',
    body: [
      { list: ['Build command runs once per deploy inside the image build, as a non-root user.', 'Start command runs when the container starts.', 'Commands are single lines; chain steps with &&.', 'Root directory points at a subfolder in a monorepo, e.g. apps/api.'] },
      { p: 'Empty fields are filled from runtime detection during the build; the values used are recorded on each deploy.' },
    ] },
  { slug: 'environment-variables', title: 'Environment variables', category: 'Configuration',
    summary: 'Secrets, build-time access and reserved names.',
    body: [
      { list: ['Values are encrypted at rest.', 'Secret values are write-only: the dashboard and API never return them, and they are masked in build logs.', 'Variables are available during the build (without being stored in the image) and at runtime.', 'Changes take effect on the next deploy.', 'PORT, ROVER_SERVICE and ROVER_DEPLOYMENT_ID are set by Rover.', 'Multi-line values are not supported yet.'] },
    ] },
  { slug: 'health-checks', title: 'Health checks', category: 'Configuration',
    summary: 'How Rover decides a deploy is ready.',
    body: [
      { p: 'After the container starts, Rover requests the health check path (default /) every 2 seconds for up to two minutes. Any status below 500 counts as healthy. After going live, the same check runs every 30 seconds and is shown on the Metrics tab.' },
      { code: '@app.get("/healthz")\ndef healthz():\n    return {"ok": True}', lang: 'python' },
    ] },
  // ---- Networking ----------------------------------------------------------------------
  { slug: 'custom-domains', title: 'URLs and custom domains', category: 'Networking',
    summary: 'Generated hostnames, DNS verification and HTTPS.',
    body: [
      { h: 'Generated URL' },
      { p: 'Each service gets <service-slug>.<platform domain>. It cannot be removed.' },
      { h: 'Add a custom domain' },
      { steps: ['Service → Domains → Add a custom domain.', 'Create the TXT record _rover-challenge.<domain> with the value shown.', 'Create a CNAME from your domain to the target shown.', 'Click Verify DNS. Routing updates without a redeploy.'] },
      { h: 'HTTPS' },
      { p: 'When the installation has HTTPS enabled, a Let’s Encrypt certificate is requested for each verified hostname on first request. Wildcard certificates are not issued.' },
      { h: 'Internal communication' },
      { p: 'Services are isolated from each other. Private service-to-service networking is planned; until then, call other services over their public URLs.' },
    ] },
  // ---- Operations ----------------------------------------------------------------------
  { slug: 'logs', title: 'Logs', category: 'Operations',
    summary: 'Build, deploy and runtime logs and events.',
    body: [
      { list: ['Build logs: image build output per deploy', 'Deploy logs: start-up, health checks, errors', 'Runtime logs: your app’s stdout and stderr', 'Events: every deploy state change'] },
      { p: 'Logs stream live in the dashboard. Search, filter by severity, copy, or download as a text file.' },
    ] },
  { slug: 'operations', title: 'Restart, redeploy and rollback', category: 'Operations',
    summary: 'Keeping a service running and recovering from bad releases.',
    body: [
      { list: ['Restart: restarts the current container, same image.', 'Stop / Start: takes the service offline and back without deleting it.', 'Redeploy: builds the same commit again.', 'Rollback: starts an earlier successful image, no build.'] },
    ] },
  { slug: 'monitoring', title: 'Resource monitoring', category: 'Operations',
    summary: 'CPU, memory, network, restarts and health.',
    body: [{ p: 'Every 30 seconds Rover samples the running container’s CPU, memory against its limit, network totals, restart count and health. The Metrics tab shows the latest values; if the service isn’t running, it shows that no samples exist instead of zeros.' }] },
  // ---- Databases -----------------------------------------------------------------------
  { slug: 'databases', title: 'Using a database', category: 'Databases',
    summary: 'Connect an external PostgreSQL until managed databases ship.',
    body: [
      { note: 'Managed databases are planned. Rover does not provision databases or back them up today.' },
      { steps: ['Create a PostgreSQL database with a provider and enable TLS.', 'Add DATABASE_URL as a secret environment variable on the service.', 'Run migrations in the start command or a separate deploy step.'] },
      { code: 'DATABASE_URL=postgresql://user:password@host:5432/app?sslmode=require', lang: 'bash' },
    ] },
  // ---- Administration ------------------------------------------------------------------
  { slug: 'workspaces', title: 'Workspaces and projects', category: 'Administration',
    summary: 'Organizing services and who can change them.',
    body: [
      { list: ['Each account starts with a personal workspace.', 'Roles: owner, admin, member. Admins can rename the workspace and delete projects and services.', 'Projects group services; a project must be empty before it can be deleted.', 'Inviting teammates from the dashboard is planned.'] },
      { h: 'API access' },
      { p: 'The REST API is documented at /api/docs. It currently uses your browser session; personal API keys are planned.' },
    ] },
  { slug: 'usage-limits', title: 'Plans and usage limits', category: 'Administration',
    summary: 'What is metered and what happens at a limit.',
    body: [
      { list: ['Instance hours are shared by all services in a workspace for the month.', 'Build minutes count the time spent building images.', 'Bandwidth counts the bytes of every request and response that reach a service through the Rover edge.','Services and custom domains are counted, not metered.', 'At a limit, new deploys are blocked until the period resets; running services are not stopped.', 'Usage resets at the start of each monthly billing period.'] },
      { p: 'Current usage is on Usage & Billing. Plan limits are on the pricing page.' },
    ] },
  // ---- Troubleshooting -----------------------------------------------------------------
  { slug: 'troubleshooting', title: 'Troubleshooting deploys', category: 'Troubleshooting',
    summary: 'The most common failures and how to fix them.',
    body: [
      { h: 'Could not detect a runtime' },
      { p: 'No package.json, Python manifest, Dockerfile or index.html in the root directory. Set the root directory or choose a runtime.' },
      { h: 'Health check failed' },
      { p: 'The app must listen on 0.0.0.0:$PORT. Listening on localhost or a hard-coded port fails. Check the deploy log for the port Rover expected.' },
      { h: 'Container exited during startup' },
      { p: 'Read the deploy log for the error. Common causes: a missing dependency, a missing environment variable, or writing to the read-only filesystem (use /tmp).' },
      { h: 'GitHub errors' },
      { p: '“GitHub installation not found” means the app was uninstalled or suspended; reconnect it in Settings. Private repositories cannot be deployed by URL.' },
      { h: 'Limit reached' },
      { p: 'Build minutes or instance hours are used up for the period. See Usage & Billing.' },
      { h: 'Build plane unavailable' },
      { p: 'The Rover installation’s build queue is down. The deploy is marked failed so nothing pretends to run; redeploy once it is back.' },
    ] },
]

export const docBySlug = (slug: string) => DOCS.find((d) => d.slug === slug)
