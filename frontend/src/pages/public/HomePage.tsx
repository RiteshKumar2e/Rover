import { useState } from 'react'
import { Box, Database, GitBranch, Globe, Hammer, KeyRound, Lock, Rocket, Server, Shield } from 'lucide-react'
import { Badge } from '@astryxdesign/core/Badge'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl'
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
  { key: 'repo', label: 'Repository', status: 'Repository connected', variant: 'accent' as const,
    log: '==> Source: github.com/your-org/shop-api (main)\n==> Auto-deploy on push: on' },
  { key: 'detect', label: 'Detect', status: 'Detected Python · FastAPI', variant: 'accent' as const,
    log: '==> Detected runtime: python (fastapi)\n==> Start: uvicorn main:app --host 0.0.0.0 --port $PORT' },
  { key: 'build', label: 'Build', status: 'Building', variant: 'accent' as const,
    log: '#6 [4/6] RUN pip install -r requirements.txt\n#6 DONE 17.9s\n==> Build finished' },
  { key: 'deploy', label: 'Deploy', status: 'Checking health', variant: 'accent' as const,
    log: '==> Starting container (memory 512 MB, cpu 0.50)\n==> Health check passed (HTTP 200)' },
  { key: 'live', label: 'Live', status: 'Live', variant: 'success' as const,
    log: '==> Your service is live\n==> https://shop-api.your-domain.example' },
]

function DeployWorkspace() {
  const [step, setStep] = useState('live')
  const narrow = useIsNarrow(520)
  const current = STEPS.find((s) => s.key === step) ?? STEPS[4]
  return (
    <Illustrative title="shop-api">
      <VStack gap={3} padding={3}>
        <SegmentedControl value={step} onChange={setStep} label="Deploy step" size="sm" layout="fill">
          {STEPS.map((s, i) => <SegmentedControlItem key={s.key} value={s.key} label={narrow ? String(i + 1) : s.label} />)}
        </SegmentedControl>
        <HStack gap={2} vAlign="center" wrap="wrap">
          <StatusDot variant={current.variant} label={current.status} />
          <Text weight="semibold">{current.status}</Text>
          <Text type="supporting">commit a41c9e2 · “Add order export”</Text>
        </HStack>
        <Code code={current.log} language="bash" />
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
      <HStack><Badge label="Build. Deploy. Run." /></HStack>
      <Heading level={1} type="display-1" textWrap="balance">Your code deserves a better place to run.</Heading>
      <Text size="xl" color="secondary" textWrap="pretty">
        Deploy applications, run services and manage your infrastructure from one straightforward cloud platform.
      </Text>
      <HStack gap={3} wrap="wrap">
        <Button label="Start building" variant="primary" size="lg" href="/register" icon={<Icon icon={Rocket} />} />
        <Button label="Explore the platform" size="lg" variant="ghost" href="/platform" />
      </HStack>
    </VStack>
  )
  return (
    <VStack gap={0}>
      <Band>
        {narrow ? <VStack gap={8}>{hero}<DeployWorkspace /></VStack>
          : <Grid columns={2} gap={10} align="center">{hero}<DeployWorkspace /></Grid>}
      </Band>

      <Band tone="muted">
        <SectionHeading eyebrow="Workloads" title="What you can run" text="Availability is listed next to each one." />
        <List hasDividers>
          {WORKLOADS.map((w) => (
            <ListItem key={w.href} label={w.title} description={w.description} href={w.href}
              startContent={<Icon icon={w.icon} color="secondary" />}
              endContent={w.availability ? <AvailabilityBadge value={w.availability} /> : undefined} />
          ))}
        </List>
      </Band>

      <Band>
        <SectionHeading eyebrow="Workflow" title="From a push to a URL" />
        <FlowDiagram label="Deploy workflow" nodes={[
          { icon: GitBranch, title: 'Push', detail: 'GitHub App or public URL' },
          { icon: Hammer, title: 'Build', detail: 'Isolated worker' },
          { icon: Box, title: 'Start', detail: 'Hardened container' },
          { icon: Shield, title: 'Check', detail: 'Health check must pass' },
          { icon: Globe, title: 'Live', detail: 'Traffic switches over' },
        ]} />
      </Band>

      <Band tone="muted">
        <Split title="Compute that tells you what it’s doing"
          text="Web services and static sites deploy from the same flow. Each deploy keeps a fixed record of its commit, settings, logs and outcome, and a failed deploy never replaces a working one."
          bullets={['Node.js, Python and any Dockerfile', 'Manual deploys, auto-deploy on push, redeploy and rollback', 'Fixed CPU and memory per instance from your plan']}
          aside={<SpecTable label="Compute" columns={['Service type', 'Status']} rows={[
            ['Web services', 'Available'], ['Static sites', 'Available'], ['Background workers', 'Planned'], ['Scheduled jobs', 'Planned'],
          ]} />} />
      </Band>

      <Band>
        <Split reverse title="Data: bring your own database for now"
          text="Managed PostgreSQL is planned. Today you connect services to an existing database with an encrypted DATABASE_URL."
          aside={<Card><VStack gap={2}><HStack gap={2} vAlign="center" wrap="wrap"><Icon icon={Database} color="secondary" /><Text weight="semibold">Databases</Text><AvailabilityBadge value="planned" /></HStack>
            <Text type="supporting">Container filesystems are read-only apart from /tmp, so persistent data lives in your database or object storage.</Text>
            <Link href="/platform/databases">How to connect one today</Link></VStack></Card>} />
      </Band>

      <Band tone="muted">
        <SectionHeading eyebrow="Networking" title="Domains, HTTPS and isolation" />
        <Grid columns={{ minWidth: 240 }} gap={6}>
          <VStack gap={2}><Icon icon={Globe} color="accent" /><Text weight="semibold">Generated URLs</Text><Text color="secondary">Every service gets its own hostname the moment it is created.</Text></VStack>
          <VStack gap={2}><Icon icon={Lock} color="accent" /><Text weight="semibold">Your domains</Text><Text color="secondary">Verified with a DNS TXT record; certificates from Let’s Encrypt when HTTPS is enabled.</Text></VStack>
          <VStack gap={2}><Icon icon={Shield} color="accent" /><Text weight="semibold">Per-service networks</Text><Text color="secondary">Services can’t reach each other or the control plane.</Text></VStack>
        </Grid>
      </Band>

      <Band>
        <Split title="Monitoring and operations" text="Logs and metrics come from the container runtime, not estimates. When there is no data, Rover says so."
          bullets={['Build, deploy and runtime logs, streamed live', 'CPU, memory, network, restarts and health every 30 seconds', 'Restart, stop, start and roll back from the dashboard']}
          aside={<Illustrative title="Runtime logs"><Code language="bash" code={'12:04:31 INFO  GET /orders 200 18ms\n12:04:35 WARN  slow query: 812ms\n12:04:36 ERROR payment provider timeout'} /></Illustrative>} />
      </Band>

      <Band tone="muted">
        <Split reverse title="The contract is small" text="Listen on $PORT, answer a health check, keep state outside the container. That’s it."
          aside={<Code language="python" title="main.py" code={'from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get("/healthz")\ndef health():\n    return {"ok": True}\n\n# start: uvicorn main:app --host 0.0.0.0 --port $PORT'} />} />
      </Band>

      <Band>
        <SectionHeading eyebrow="Management" title="Workspaces, projects and limits you can read" />
        <CheckList items={['Projects group the services that belong together', 'Every deploy, setting change and sign-in lands in an audit log',
          'Instance hours and build minutes are metered and shown against your plan', 'Plan limits are configuration, not code']} />
      </Band>

      <Band tone="muted">
        <Split title="Security by separation" text="The part of Rover that stores accounts and secrets never builds or runs customer code."
          bullets={['Builds run on isolated workers with BuildKit', 'Containers drop all Linux capabilities and run read-only', 'Secrets are encrypted, write-only and masked in logs']}
          aside={<FlowDiagram label="Security layers" nodes={[{ icon: KeyRound, title: 'Control plane', detail: 'Accounts, secrets' }, { icon: Hammer, title: 'Build plane', detail: 'Isolated builds' }, { icon: Server, title: 'Runtime plane', detail: 'Hardened containers' }]} />} />
        <Link href="/security">Read the security model</Link>
      </Band>

      <Band>
        <SectionHeading eyebrow="Pricing" title="Start free" text="Quotas below are read from the live plan configuration." />
        <PlanCards />
        <Link href="/pricing">Compare plans</Link>
      </Band>

      <Band tone="muted">
        <SectionHeading eyebrow="Learn" title="Documentation and guides" />
        <Grid columns={{ minWidth: 240 }} gap={4}>
          {DEVELOPERS.map((d) => (
            <Card key={d.href}><VStack gap={1}><HStack gap={2} vAlign="center"><Icon icon={d.icon} size="sm" color="secondary" /><Link href={d.href} weight="semibold">{d.title}</Link></HStack>
              <Text type="supporting">{d.description}</Text></VStack></Card>
          ))}
        </Grid>
      </Band>

      <Band narrow>
        <SectionHeading eyebrow="FAQ" title="Questions" />
        <FAQ items={[
          ['What can I deploy on Rover?', 'Web services in Node.js or Python, anything with a Dockerfile (including Go and Rust), and static sites.'],
          ['Are free services always on?', 'No. Free services may sleep after inactivity. They are meant for development and hobby projects.'],
          ['How is my code isolated?', 'Builds run on dedicated workers; each service runs in its own hardened container and network. Production installations should add a sandboxed runtime such as gVisor.'],
          ['Do I need to connect GitHub?', 'Not for public repositories. The GitHub App adds private repositories, commit selection and auto-deploy.'],
          ['What happens when I hit a limit?', 'New deploys are blocked until the next period; running services keep running. There are no surprise charges.'],
        ]} />
      </Band>

      <CTABand title="Deploy something today" text="Free plan, no credit card." secondary={{ label: 'Read the docs', href: '/docs/getting-started' }} />
    </VStack>
  )
}
