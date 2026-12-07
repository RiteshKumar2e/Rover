import type { ReactNode } from 'react'
import {
  Activity, Box, Cpu, Database, FileCode2, GitBranch, Globe, Hammer, HeartPulse, KeyRound, Lock, Network, RotateCcw,
  ScrollText, Server, Shield, Workflow,
} from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Grid } from '@astryxdesign/core/Grid'
import { HStack } from '@astryxdesign/core/HStack'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { ProgressBar } from '@astryxdesign/core/ProgressBar'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import {
  Band, CTABand, Code, CronExplainer, FeatureGrid, FlowDiagram, Illustrative, PageHero, SectionHeading, SpecTable,
  Split, Timeline,
} from './blocks'
import { PLATFORM, type Availability } from './nav'

export interface Product { slug: string; title: string; description: string; availability: Availability; body: () => ReactNode }

const meta = (slug: string) => PLATFORM.find((p) => p.href === `/platform/${slug}`)!

function PlannedNotice({ what }: { what: string }) {
  return (
    <Banner status="info" title={`${what} are planned, not available yet`}
      description="This page describes the intended design so you can plan ahead. Nothing here can be created in the dashboard today." />
  )
}

const ServiceDashboardPreview = () => (
  <Illustrative title="api · your-org/api · main">
    <VStack gap={3} padding={4}>
      <HStack gap={2} vAlign="center"><StatusDot variant="success" label="Live" /><Text weight="semibold">Live</Text>
        <Text type="supporting">https://api.your-domain.example</Text></HStack>
      <MetadataList label={{ position: 'start', width: 130 }}>
        <MetadataListItem label="Runtime"><Text>Python · FastAPI</Text></MetadataListItem>
        <MetadataListItem label="Instance"><Text>512 MB · 0.5 vCPU</Text></MetadataListItem>
        <MetadataListItem label="Health check"><Text>GET /healthz → 200</Text></MetadataListItem>
        <MetadataListItem label="Last deploy"><Text>a41c9e2 · “Add rate limits”</Text></MetadataListItem>
      </MetadataList>
    </VStack>
  </Illustrative>
)

const LogPreview = ({ lines, title = 'Runtime logs' }: { lines: string; title?: string }) => (
  <Illustrative title={title}><Code code={lines} language="bash" /></Illustrative>
)

export const PRODUCTS: Product[] = [
  {
    slug: 'web-services', ...pick('web-services'),
    body: () => (
      <>
        <PageHero eyebrow="Web services" availability="available" title="Run your API from a Git repository"
          lead="Point Rover at a repository. It detects the runtime, builds an image on an isolated worker, starts it with fixed CPU and memory, and sends traffic once your health check passes."
          actions={<><Button label="Deploy a web service" variant="primary" href="/register" /><Button label="Read the guide" variant="ghost" href="/docs/web-services" /></>}
          aside={<ServiceDashboardPreview />} />
        <Band tone="muted">
          <SectionHeading eyebrow="Runtimes" title="What Rover detects and how it starts it"
            text="Every command can be overridden in the service settings. Anything else deploys with a Dockerfile." />
          <SpecTable label="Runtime support" columns={['Runtime', 'Detected from', 'Default start', 'Auto-detected']} rows={[
            ['Node.js', 'package.json (npm, pnpm, yarn, bun)', 'npm start / main', true],
            ['Express, Fastify, NestJS', 'dependencies in package.json', 'start script', true],
            ['Python', 'requirements.txt, pyproject.toml, Pipfile', 'python main.py', true],
            ['FastAPI', 'fastapi dependency', 'uvicorn …:app', true],
            ['Flask', 'flask dependency', 'gunicorn …:app', true],
            ['Django', 'django dependency + manage.py', 'gunicorn <project>.wsgi', true],
            ['Go, Rust, anything else', 'Dockerfile', 'your CMD', 'With Dockerfile'],
          ]} />
        </Band>
        <Band>
          <Split title="Your app’s contract with Rover" bullets={[
            'Listen on 0.0.0.0 and the port in $PORT (10000 by default).',
            'Answer the health check path with a status below 500 within two minutes of starting.',
            'Write logs to stdout and stderr; they are collected and searchable.',
            'Keep state in a database or external storage. The container filesystem is read-only apart from /tmp.',
          ]} aside={<Code language="javascript" title="server.js" code={`import express from 'express'\n\nconst app = express()\napp.get('/healthz', (_req, res) => res.send('ok'))\n\nconst port = process.env.PORT || 10000\napp.listen(port, '0.0.0.0', () => console.log('listening on', port))`} />} />
        </Band>
        <Band tone="muted">
          <FeatureGrid items={[
            { icon: KeyRound, title: 'Environment variables', text: 'Encrypted at rest; secret values are write-only and masked in logs.' },
            { icon: HeartPulse, title: 'Health-checked deploys', text: 'Traffic only moves after the new version responds. Failed deploys leave the old one serving.' },
            { icon: Globe, title: 'URLs and domains', text: 'A generated hostname for every service, plus your own verified domains.' },
            { icon: ScrollText, title: 'Logs', text: 'Build, deploy and runtime logs, streamed live and downloadable.' },
            { icon: Cpu, title: 'Fixed resources', text: 'Memory, CPU and process limits come from your plan; no noisy neighbours inside your container.' },
            { icon: RotateCcw, title: 'Scaling', text: 'One instance per service today. Horizontal scaling is planned.', badge: 'Planned' },
          ]} />
        </Band>
        <CTABand title="Deploy your first web service" text="Public repositories work without connecting GitHub." secondary={{ label: 'Quickstarts', href: '/quickstarts' }} />
      </>
    ),
  },
  {
    slug: 'frontend-apps', ...pick('frontend-apps'),
    body: () => (
      <>
        <PageHero eyebrow="Front-end apps" availability="available" title="Your frontend, running as a real service"
          lead="Every service on Rover is a managed server process. React and Vite builds are served by Rover's Node.js production server with client-side routing, caching and compression; Next.js runs with next start."
          actions={<><Button label="Deploy a front-end app" variant="primary" href="/register" /><Button label="Front-end guide" variant="ghost" href="/docs/frontend-apps" /></>} />
        <Band tone="muted">
          <SectionHeading eyebrow="Pipeline" title="What happens on every push" />
          <FlowDiagram label="Front-end app pipeline" nodes={[
            { icon: GitBranch, title: 'Checkout', detail: 'Shallow clone of your branch' },
            { icon: Hammer, title: 'Build', detail: 'npm ci && npm run build in Node 22' },
            { icon: Box, title: 'Package', detail: 'Node.js image with your build output' },
            { icon: Server, title: 'Run', detail: 'Node.js server on $PORT, health-checked' },
            { icon: Globe, title: 'Live', detail: 'Your URL, HTTPS when enabled' },
          ]} />
        </Band>
        <Band>
          <SectionHeading title="Frameworks and their start command" text="Detected automatically; all of them run as Node.js web services." />
          <SpecTable label="Frameworks" columns={['Framework', 'Build command', 'Start command']} rows={[
            ['Vite (React, Vue, Svelte)', 'npm install && npm run build', 'node .rover/spa-server.mjs dist'],
            ['Create React App', 'npm install && npm run build', 'node .rover/spa-server.mjs build'],
            ['Angular', 'npm install && npm run build', 'node .rover/spa-server.mjs dist/<project>/browser'],
            ['Astro', 'npm install && npm run build', 'node .rover/spa-server.mjs dist'],
            ['Next.js', 'npm install && npm run build', 'npm start (next start)'],
            ['Plain HTML', 'none', 'node .rover/spa-server.mjs .'],
          ]} />
          <Text type="supporting">Rover adds the server file at build time; an app with its own start script runs that instead. Check the Angular output folder in the start command.</Text>
        </Band>
        <CTABand title="Ship your frontend" secondary={{ label: 'Templates', href: '/templates' }} />
      </>
    ),
  },
  {
    slug: 'deployments', ...pick('deployments'),
    body: () => (
      <>
        <PageHero eyebrow="Deployments" availability="available" title="Every deploy is a record you can trust"
          lead="Each deploy moves through a fixed set of states that the build worker reports. Nothing is marked live until the new version answers its health check."
          aside={<Illustrative title="Deploy a41c9e2"><VStack padding={4}><Timeline items={[
            { status: 'done', title: 'Queued', detail: 'Triggered by a push to main' },
            { status: 'done', title: 'Preparing', detail: 'Picked up by a build worker' },
            { status: 'done', title: 'Building', detail: 'Image built in 48s' },
            { status: 'done', title: 'Deploying', detail: 'Health check passed' },
            { status: 'active', title: 'Live', detail: 'Previous version retired' },
          ]} /></VStack></Illustrative>} />
        <Band tone="muted">
          <SectionHeading eyebrow="Triggers" title="Three ways to start a deploy" />
          <FeatureGrid items={[
            { icon: GitBranch, title: 'Push to deploy', text: 'With the Rover GitHub App, pushes to the tracked branch deploy automatically. Commit statuses report back to GitHub.' },
            { icon: Hammer, title: 'Manual deploy', text: 'Deploy the latest commit or a specific SHA from the dashboard or API.' },
            { icon: RotateCcw, title: 'Rollback', text: 'Restore any earlier successful deploy. Its image is reused, so there is no rebuild.' },
          ]} />
        </Band>
        <Band>
          <Split title="When a deploy fails" text="The previous version keeps serving. The failed deploy keeps its full build and deploy logs and the error that stopped it." bullets={[
            'Build errors stop before anything is started.',
            'A container that exits or fails its health check is removed.',
            'A newer deploy replaces older ones still waiting in the queue.',
            'You can cancel a deploy at any stage before it goes live.',
          ]} aside={<LogPreview title="Deploy log" lines={`==> Starting container (memory 512 MB, cpu 0.50)\n==> Waiting for the app to respond on port 10000 at /healthz\nError: Cannot find module 'dotenv'\n==> Deployment failed: Container exited (code 1) during startup\n==> Previous deploy a41c9e2 is still live`} />} />
        </Band>
        <CTABand title="See it on your own code" secondary={{ label: 'Deploy docs', href: '/docs/deploys' }} />
      </>
    ),
  },
  {
    slug: 'observability', ...pick('observability'),
    body: () => (
      <>
        <PageHero eyebrow="Observability" availability="available" title="See what your service is doing"
          lead="Logs from every stage, plus CPU, memory, network, restarts and health sampled from the container runtime every 30 seconds. When there is no data, Rover says so instead of drawing a flat line." />
        <Band tone="muted">
          <Grid columns={{ minWidth: 320 }} gap={4}>
            <LogPreview lines={`12:04:31 INFO  GET /orders 200 18ms\n12:04:32 INFO  GET /orders/81 200 9ms\n12:04:35 WARN  slow query: 812ms\n12:04:36 ERROR payment provider timeout`} />
            <Illustrative title="Resources">
              <VStack gap={3} padding={4}>
                <Text type="supporting">Memory · 212 MB of 512 MB</Text>
                <ProgressBar label="Memory" isLabelHidden value={212} max={512} />
                <Text type="supporting">CPU · 7.4%</Text>
                <ProgressBar label="CPU" isLabelHidden value={7.4} max={100} />
                <Text type="supporting">Restarts · 0 · Health check passing</Text>
              </VStack>
            </Illustrative>
          </Grid>
        </Band>
        <Band>
          <SectionHeading title="What is collected" />
          <SpecTable label="Signals" columns={['Signal', 'Source', 'Available']} rows={[
            ['Build logs', 'BuildKit output per deploy', true],
            ['Deploy logs', 'Worker steps and container start', true],
            ['Runtime logs', 'Container stdout / stderr', true],
            ['Deploy events', 'Every state transition', true],
            ['CPU, memory, network, restarts', 'Container runtime, every 30 s', true],
            ['Health', 'Your health check path, every 30 s', true],
            ['Deploy notifications', 'Dashboard notifications on success or failure', true],
            ['Alerts and thresholds', 'Planned', false],
            ['Log retention controls and drains', 'Planned', false],
          ]} />
        </Band>
        <CTABand title="Logs without extra setup" secondary={{ label: 'Logs documentation', href: '/docs/logs' }} />
      </>
    ),
  },
  {
    slug: 'domains', ...pick('domains'),
    body: () => (
      <>
        <PageHero eyebrow="Domains & HTTPS" availability="available" title="A URL on day one, your domain when you’re ready"
          lead="Every service gets {service}.{platform domain}. Add your own domain, prove you own it with a DNS record, and Rover updates routing without a redeploy." />
        <Band tone="muted">
          <SectionHeading title="The three records involved" />
          <SpecTable label="DNS records" columns={['Record', 'Name', 'Value', 'Purpose']} rows={[
            ['TXT', '_rover-challenge.app.example.com', 'rover-verify-…', 'Proves you control the domain'],
            ['CNAME', 'app.example.com', 'shown in your dashboard', 'Sends traffic to Rover'],
            ['A (apex domains)', 'example.com', 'your provider’s ALIAS/flattening', 'Apex domains cannot use CNAME'],
          ]} />
        </Band>
        <Band>
          <FlowDiagram label="Custom domain setup" nodes={[
            { icon: Globe, title: 'Add domain', detail: 'In the service’s Domains tab' },
            { icon: FileCode2, title: 'Create records', detail: 'TXT + CNAME at your DNS host' },
            { icon: Shield, title: 'Verify', detail: 'Rover checks the TXT record' },
            { icon: Lock, title: 'HTTPS', detail: 'Let’s Encrypt certificate on first request' },
          ]} />
          <Text type="supporting">Certificates are issued per hostname over HTTP validation; wildcard certificates are not offered. HTTPS depends on the installation enabling it.</Text>
        </Band>
        <CTABand title="Bring your domain" secondary={{ label: 'Domain docs', href: '/docs/custom-domains' }} />
      </>
    ),
  },
  {
    slug: 'private-networking', ...pick('private-networking'),
    body: () => (
      <>
        <PageHero eyebrow="Private networking" availability="partial" title="Isolated by default"
          lead="Each service runs on its own network that only the edge proxy can reach. Other customers’ services, and Rover’s own control plane, are not on it." />
        <Band tone="muted">
          <SectionHeading title="What exists today and what is planned" />
          <SpecTable label="Networking" columns={['Capability', 'Status']} rows={[
            ['Per-service network, isolated from other services', 'Available'],
            ['Control plane (API, database, queue) unreachable from customer containers', 'Available'],
            ['Egress firewall blocking cloud metadata and private ranges (host script)', 'Available'],
            ['Private service-to-service hostnames within a project', 'Planned'],
            ['Private services with no public URL', 'Planned'],
          ]} />
        </Band>
        <Band>
          <FlowDiagram label="Network boundaries" nodes={[
            { icon: Globe, title: 'Internet', detail: 'HTTPS to your hostname' },
            { icon: Shield, title: 'Edge proxy', detail: 'Only shared component' },
            { icon: Network, title: 'Service network', detail: 'One per service' },
            { icon: Box, title: 'Your container', detail: 'No route to other tenants' },
          ]} />
          <Text type="supporting">Until private service-to-service networking ships, services talk to each other over their public HTTPS URLs.</Text>
        </Band>
        <CTABand title="Read the security model" primary={{ label: 'Security at Rover', href: '/security' }} />
      </>
    ),
  },
  {
    slug: 'background-workers', ...pick('background-workers'),
    body: () => (
      <>
        <PageHero eyebrow="Background workers" availability="planned" title="Processes that don’t serve HTTP"
          lead="Queue consumers and long-running jobs, deployed from Git like a web service but without a public URL or health-checked port." />
        <Band><PlannedNotice what="Background workers" /></Band>
        <Band tone="muted">
          <SectionHeading title="Intended design" />
          <FlowDiagram label="Worker architecture" nodes={[
            { icon: Server, title: 'Web service', detail: 'Enqueues a job' },
            { icon: Database, title: 'Queue', detail: 'Redis or your broker' },
            { icon: Workflow, title: 'Worker', detail: 'Consumes jobs', muted: true },
            { icon: ScrollText, title: 'Logs', detail: 'Same log viewer', muted: true },
          ]} />
          <Text color="secondary">Workers will share deploys, environment variables, logs and restart behaviour with web services. Until then, run a consumer inside a web service process that also exposes a small health endpoint.</Text>
        </Band>
        <CTABand title="Start with a web service" secondary={{ label: 'See the roadmap in the changelog', href: '/changelog' }} />
      </>
    ),
  },
  {
    slug: 'cron-jobs', ...pick('cron-jobs'),
    body: () => (
      <>
        <PageHero eyebrow="Scheduled jobs" availability="planned" title="Run a command on a schedule"
          lead="Scheduled jobs will run a command from your repository on a cron schedule, with each run’s logs and exit status kept in history." />
        <Band><PlannedNotice what="Scheduled jobs" /></Band>
        <Band tone="muted">
          <Split title="Cron expressions, explained" text="Schedules use the standard five-field format in UTC. Try one; this explainer works today." bullets={[
            'Runs that are still going when the next one is due will be skipped, not stacked.',
            'Each run gets the same environment variables as its service.',
            'Retries on failure are not planned for the first version.',
          ]} aside={<CronExplainer />} />
        </Band>
        <CTABand title="Need a schedule today?" text="Use your web service with an external scheduler calling an authenticated endpoint." primary={{ label: 'Read the docs', href: '/docs/getting-started' }} />
      </>
    ),
  },
  {
    slug: 'databases', ...pick('databases'),
    body: () => (
      <>
        <PageHero eyebrow="Databases" availability="planned" title="Managed PostgreSQL is on the way"
          lead="Rover does not provision databases yet. Until it does, connect your services to any PostgreSQL you already run, using an encrypted environment variable." />
        <Band><PlannedNotice what="Managed databases" /></Band>
        <Band tone="muted">
          <Split title="Use an existing database today" bullets={[
            'Create the database with your provider and allow connections from the internet over TLS.',
            'Add DATABASE_URL to your service as a secret environment variable.',
            'Run migrations in your build or start command.',
          ]} aside={<Code language="bash" title="Start command" code={`alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`} />} />
        </Band>
        <Band>
          <SectionHeading title="Planned scope" />
          <FeatureGrid items={[
            { icon: Database, title: 'PostgreSQL instances', text: 'Provisioned per project with storage counted against your plan.', badge: 'Planned' },
            { icon: KeyRound, title: 'Credentials', text: 'Injected into linked services as a secret DATABASE_URL.', badge: 'Planned' },
            { icon: RotateCcw, title: 'Backups', text: 'Daily backups with restore to a new instance.', badge: 'Planned' },
            { icon: Activity, title: 'Monitoring', text: 'Connections, storage and query latency.', badge: 'Planned' },
          ]} />
        </Band>
        <CTABand title="Deploy the app now, add the database later" />
      </>
    ),
  },
]

function pick(slug: string) {
  const m = meta(slug)
  return { title: m.title, description: m.description, availability: m.availability as Availability }
}

export const productBySlug = (slug: string) => PRODUCTS.find((p) => p.slug === slug)

export const ProductCard = ({ p }: { p: Product }) => (
  <Card><VStack gap={1}><Text weight="semibold">{p.title}</Text><Text type="supporting">{p.description}</Text></VStack></Card>
)
