import { useState } from 'react'
import {
  ArrowUpRight, Box, Check, Database, GitBranch, Globe, Hammer, KeyRound, Lock, Rocket, Server, Shield,
} from 'lucide-react'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { PlanCards } from '../../features/PlanCards'
import { usePageMeta } from '../../hooks/usePageMeta'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import {
  AvailabilityBadge, Band, CTABand, CheckList, Code, FAQ, FlowDiagram, Illustrative, SectionHeading, SpecTable, Split,
} from '../../site/blocks'
import { DEVELOPERS, PLATFORM } from '../../site/nav'

/* Illustrative deployment workspace: each step shows what the dashboard reports at that point. */
const STEPS = [
  {
    key: 'repo',
    label: 'Repository',
    status: 'Repository connected',
    variant: 'accent' as const,
    meta: 'github.com/your-org/shop-api · main',
    log: '$ git fetch origin main\n==> Source: github.com/your-org/shop-api (main)\n==> Commit: a41c9e2 "Add order export"\n==> Auto-deploy on push: enabled',
  },
  {
    key: 'detect',
    label: 'Detect',
    status: 'Detected Python · FastAPI',
    variant: 'accent' as const,
    meta: 'requirements.txt · uvicorn',
    log: '==> Analyzing repository structure\n==> Detected runtime: python (fastapi)\n==> Build: pip install -r requirements.txt\n==> Start: uvicorn main:app --host 0.0.0.0 --port $PORT',
  },
  {
    key: 'build',
    label: 'Build',
    status: 'Building image',
    variant: 'accent' as const,
    meta: 'BuildKit · isolated worker',
    log: '#4 [2/6] COPY requirements.txt .\n#5 [3/6] RUN pip install --no-cache-dir -r requirements.txt\n#5 DONE 14.2s\n==> Pushing immutable image digest sha256:9f3c...81a',
  },
  {
    key: 'deploy',
    label: 'Deploy',
    status: 'Checking health',
    variant: 'accent' as const,
    meta: 'GET /healthz · 512 MB RAM · 0.50 CPU',
    log: '==> Starting hardened container (read-only rootfs)\n==> Waiting for HTTP 200 on /healthz\n==> Health check passed in 380ms (HTTP 200)\n==> Routing traffic to new instance',
  },
  {
    key: 'live',
    label: 'Live',
    status: 'Live',
    variant: 'success' as const,
    meta: 'https://shop-api.your-domain.example',
    log: '==> Deployment complete\n==> Service live at https://shop-api.your-domain.example\n==> Previous instance drained cleanly',
  },
]

function DeployWorkspace() {
  const [step, setStep] = useState('live')
  const narrow = useIsNarrow(520)
  const index = Math.max(0, STEPS.findIndex((s) => s.key === step))
  const current = STEPS[index] ?? STEPS[4]
  return (
    <Illustrative title="shop-api · main">
      <VStack gap={3} padding={4}>
        <div className="rover-step-row" role="tablist" aria-label="Deployment pipeline steps">
          {STEPS.map((s, i) => {
            const selected = s.key === step
            return (
              <button
                key={s.key}
                type="button"
                role="tab"
                aria-selected={selected}
                className="rover-step-btn"
                onClick={() => setStep(s.key)}
              >
                {narrow ? String(i + 1) : s.label}
              </button>
            )
          })}
        </div>

        <HStack gap={2} hAlign="between" vAlign="center" wrap="wrap">
          <HStack gap={2} vAlign="center">
            <StatusDot variant={current.variant} label={current.status} isPulsing={current.key === 'build' || current.key === 'deploy'} />
            <Text weight="semibold">{current.status}</Text>
          </HStack>
          <Text type="code" size="sm" color="secondary">
            Step {index + 1} of {STEPS.length}
          </Text>
        </HStack>

        <HStack gap={3} hAlign="between" vAlign="center" wrap="wrap" padding={3} style={{
          background: 'var(--color-background-muted)',
          border: '1px solid var(--color-border)',
          borderRadius: '8px',
        }}>
          <HStack gap={2} vAlign="center">
            <Icon icon={GitBranch} size="sm" color="secondary" />
            <Text type="code" size="sm">a41c9e2</Text>
            <Text type="supporting">“Add order export”</Text>
          </HStack>
          <HStack gap={1.5} vAlign="center">
            {current.key === 'live' ? <Icon icon={Globe} size="sm" color="success" /> : null}
            <Text type="code" size="sm" color={current.key === 'live' ? 'primary' : 'secondary'}>
              {current.meta}
            </Text>
          </HStack>
        </HStack>

        <div className="rover-terminal">
          <pre>{current.log}</pre>
        </div>
      </VStack>
    </Illustrative>
  )
}

const WORKLOADS = PLATFORM.filter((p) => ['Web services', 'Static sites', 'Background workers', 'Scheduled jobs', 'Databases'].includes(p.title))

export function HomePage() {
  usePageMeta(null)
  const narrow = useIsNarrow(960)
  const hero = (
    <VStack gap={5}>
      <HStack gap={2} vAlign="center">
        <span className="rover-eyebrow">Developer Cloud Platform</span>
      </HStack>
      <Heading level={1} type="display-1" textWrap="balance" style={{ letterSpacing: '-0.025em' }}>
        Your code deserves a better place to run.
      </Heading>
      <Text size="xl" color="secondary" textWrap="pretty">
        Deploy web applications, APIs, and static sites directly from Git. Rover handles isolated builds, TLS certificates, and runtime logs from one calm console.
      </Text>
      <HStack gap={3} wrap="wrap">
        <Button label="Start building" variant="primary" size="lg" href="/register" icon={<Icon icon={Rocket} />} />
        <Button label="Explore the platform" size="lg" variant="secondary" href="/platform" />
      </HStack>
      <HStack gap={4} wrap="wrap" paddingBlockStart={1}>
        <HStack gap={1.5} vAlign="center">
          <Icon icon={Check} size="sm" color="success" />
          <Text type="supporting">Free plan available</Text>
        </HStack>
        <HStack gap={1.5} vAlign="center">
          <Icon icon={Check} size="sm" color="success" />
          <Text type="supporting">No credit card required</Text>
        </HStack>
        <HStack gap={1.5} vAlign="center">
          <Icon icon={Check} size="sm" color="success" />
          <Text type="supporting">Public Git or GitHub App</Text>
        </HStack>
      </HStack>
    </VStack>
  )

  return (
    <VStack gap={0}>
      <Band grid>
        {narrow ? <VStack gap={8}>{hero}<DeployWorkspace /></VStack>
          : <Grid columns={2} gap={10} align="center">{hero}<DeployWorkspace /></Grid>}
      </Band>

      <Band tone="muted">
        <SectionHeading
          eyebrow="Workloads"
          title="What you can run on Rover"
          text="Every capability below reflects the actual platform state—available workloads are live today, and planned ones are clearly marked."
        />
        <Card padding={0}>
          <List hasDividers>
            {WORKLOADS.map((w) => (
              <ListItem key={w.href} label={w.title} description={w.description} href={w.href}
                startContent={<Icon icon={w.icon} color="secondary" />}
                endContent={w.availability ? <AvailabilityBadge value={w.availability} /> : undefined} />
            ))}
          </List>
        </Card>
      </Band>

      <Band>
        <SectionHeading
          eyebrow="Workflow"
          title="From a Git push to a live URL"
          text="A deterministic, five-stage pipeline where failed builds never replace a healthy running service."
        />
        <FlowDiagram label="Deploy workflow" nodes={[
          { icon: GitBranch, title: 'Push', detail: 'GitHub App or public URL' },
          { icon: Hammer, title: 'Build', detail: 'Isolated BuildKit worker' },
          { icon: Box, title: 'Start', detail: 'Hardened container' },
          { icon: Shield, title: 'Check', detail: 'Health check must pass' },
          { icon: Globe, title: 'Live', detail: 'Traffic switches over' },
        ]} />
      </Band>

      <Band tone="muted">
        <Split
          title="Compute that tells you what it’s doing"
          text="Web services and static sites deploy from the same flow. Each deploy keeps a fixed record of its commit, settings, logs and outcome, and a failed deploy never replaces a working one."
          bullets={[
            'Node.js, Python and any Dockerfile',
            'Manual deploys, auto-deploy on push, redeploy and rollback',
            'Fixed CPU and memory per instance from your plan',
          ]}
          aside={
            <SpecTable label="Compute" columns={['Service type', 'Status']} rows={[
              ['Web services', 'Available'],
              ['Static sites', 'Available'],
              ['Background workers', 'Planned'],
              ['Scheduled jobs', 'Planned'],
            ]} />
          }
        />
      </Band>

      <Band>
        <Split
          reverse
          title="Data: bring your own database for now"
          text="Managed PostgreSQL is planned. Today you connect services to an existing database with an encrypted DATABASE_URL."
          aside={
            <Card padding={5}>
              <VStack gap={3}>
                <HStack gap={2} vAlign="center" hAlign="between" wrap="wrap">
                  <HStack gap={2} vAlign="center">
                    <Icon icon={Database} color="secondary" />
                    <Text weight="semibold">Managed Databases</Text>
                  </HStack>
                  <AvailabilityBadge value="planned" />
                </HStack>
                <Text color="secondary">
                  Container filesystems are read-only apart from /tmp, so persistent data lives in your database or object storage.
                </Text>
                <HStack>
                  <Link href="/platform/databases">How to connect one today</Link>
                </HStack>
              </VStack>
            </Card>
          }
        />
      </Band>

      <Band tone="muted">
        <SectionHeading eyebrow="Networking" title="Domains, HTTPS and isolation" />
        <Grid columns={{ minWidth: 260 }} gap={6}>
          <Card padding={5}>
            <VStack gap={2}>
              <Icon icon={Globe} color="accent" />
              <Text weight="semibold">Generated URLs</Text>
              <Text color="secondary">Every service gets its own hostname the moment it is created.</Text>
            </VStack>
          </Card>
          <Card padding={5}>
            <VStack gap={2}>
              <Icon icon={Lock} color="accent" />
              <Text weight="semibold">Your domains</Text>
              <Text color="secondary">Verified with a DNS TXT record; certificates from Let’s Encrypt when HTTPS is enabled.</Text>
            </VStack>
          </Card>
          <Card padding={5}>
            <VStack gap={2}>
              <Icon icon={Shield} color="accent" />
              <Text weight="semibold">Per-service networks</Text>
              <Text color="secondary">Services can’t reach each other or the control plane.</Text>
            </VStack>
          </Card>
        </Grid>
      </Band>

      <Band>
        <Split
          title="Monitoring and operations"
          text="Logs and metrics come from the container runtime, not estimates. When there is no data, Rover says so."
          bullets={[
            'Build, deploy and runtime logs, streamed live',
            'CPU, memory, network, restarts and health every 30 seconds',
            'Restart, stop, start and roll back from the dashboard',
          ]}
          aside={
            <Illustrative title="Runtime logs · shop-api">
              <div className="rover-terminal" style={{ margin: '14px' }}>
                <pre>{'12:04:31 INFO  GET /orders 200 18ms\n12:04:35 WARN  slow query: 812ms\n12:04:36 ERROR payment provider timeout'}</pre>
              </div>
            </Illustrative>
          }
        />
      </Band>

      <Band tone="muted">
        <Split
          reverse
          title="The contract is small"
          text="Listen on $PORT, answer a health check, keep state outside the container. That’s it."
          aside={
            <Code
              language="python"
              title="main.py"
              code={'from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get("/healthz")\ndef health():\n    return {"ok": True}\n\n# start: uvicorn main:app --host 0.0.0.0 --port $PORT'}
            />
          }
        />
      </Band>

      <Band>
        <SectionHeading eyebrow="Management" title="Workspaces, projects and limits you can read" />
        <Card padding={6}>
          <CheckList items={[
            'Projects group the services that belong together',
            'Every deploy, setting change and sign-in lands in an audit log',
            'Instance hours and build minutes are metered and shown against your plan',
            'Plan limits are configuration, not code',
          ]} />
        </Card>
      </Band>

      <Band tone="muted">
        <Split
          title="Security by separation"
          text="The part of Rover that stores accounts and secrets never builds or runs customer code."
          bullets={[
            'Builds run on isolated workers with BuildKit',
            'Containers drop all Linux capabilities and run read-only',
            'Secrets are encrypted, write-only and masked in logs',
          ]}
          aside={
            <FlowDiagram
              label="Security layers"
              nodes={[
                { icon: KeyRound, title: 'Control plane', detail: 'Accounts, secrets' },
                { icon: Hammer, title: 'Build plane', detail: 'Isolated builds' },
                { icon: Server, title: 'Runtime plane', detail: 'Hardened containers' },
              ]}
            />
          }
        />
        <HStack>
          <Link href="/security">Read the security model</Link>
        </HStack>
      </Band>

      <Band>
        <SectionHeading eyebrow="Pricing" title="Start free" text="Quotas below are read from the live plan configuration." />
        <PlanCards />
        <HStack>
          <Link href="/pricing">Compare plans</Link>
        </HStack>
      </Band>

      <Band tone="muted">
        <SectionHeading eyebrow="Learn" title="Documentation and guides" />
        <Grid columns={{ minWidth: 240 }} gap={4}>
          {DEVELOPERS.map((d) => (
            <Card key={d.href} padding={4}>
              <VStack gap={1.5}>
                <HStack gap={2} vAlign="center" hAlign="between">
                  <HStack gap={2} vAlign="center">
                    <Icon icon={d.icon} size="sm" color="accent" />
                    <Link href={d.href} weight="semibold">{d.title}</Link>
                  </HStack>
                  <Icon icon={ArrowUpRight} size="xsm" color="secondary" />
                </HStack>
                <Text type="supporting">{d.description}</Text>
              </VStack>
            </Card>
          ))}
        </Grid>
      </Band>

      <Band narrow>
        <SectionHeading eyebrow="FAQ" title="Common questions" />
        <FAQ items={[
          ['What can I deploy on Rover?', 'Web services in Node.js or Python, anything with a Dockerfile (including Go and Rust), and static sites.'],
          ['Are free services always on?', 'No. Free services may sleep after inactivity. They are meant for development and hobby projects.'],
          ['How is my code isolated?', 'Builds run on dedicated workers; each service runs in its own hardened container and network. Production installations should add a sandboxed runtime such as gVisor.'],
          ['Do I need to connect GitHub?', 'Not for public repositories. The GitHub App adds private repositories, commit selection and auto-deploy.'],
          ['What happens when I hit a limit?', 'New deploys are blocked until the next period; running services keep running. There are no surprise charges.'],
        ]} />
      </Band>

      <CTABand
        title="Deploy something today"
        text="Free plan, no credit card."
        secondary={{ label: 'Read the docs', href: '/docs/getting-started' }}
      />
    </VStack>
  )
}
