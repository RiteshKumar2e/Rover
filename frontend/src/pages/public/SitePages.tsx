import { Navigate, useParams } from 'react-router-dom'
import {
  Activity, Box, Cpu, Database, FileLock2, GitBranch, Globe, Hammer, KeyRound, Lock, Network,
  Scale, ScrollText, Server, Shield, ShieldAlert, UserCheck, Users,
} from 'lucide-react'
import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { usePageMeta } from '../../lib/usePageMeta'
import { CONTACT_EMAIL } from '../../features/legal'
import {
  AvailabilityBadge, Band, CTABand, CheckList, FeatureGrid, FlowDiagram, PageHero, SectionHeading, SpecTable, Split,
} from '../../site/blocks'
import { PLATFORM, SOLUTIONS } from '../../site/nav'
import { PRODUCTS, productBySlug } from '../../site/products'

/* ---- Platform ---------------------------------------------------------------------------------- */
function PlaneCard({ icon, name, owns, never }: { icon: typeof Server; name: string; owns: string[]; never: string }) {
  return (
    <Card padding={5}>
      <VStack gap={3}>
        <HStack gap={2} vAlign="center"><Icon icon={icon} color="accent" /><Heading level={3}>{name}</Heading></HStack>
        <CheckList items={owns} />
        <Text type="supporting">{never}</Text>
      </VStack>
    </Card>
  )
}

export function PlatformPage() {
  usePageMeta('Platform', 'How Rover works: a control plane that never runs your code, isolated build workers, and a hardened runtime with per-service networks.')
  return (
    <>
      <PageHero eyebrow="Platform" title="Three planes, one boundary that matters"
        lead="Rover separates the systems that manage your account from the systems that touch your code. The part that stores your settings never builds or runs anything."
        actions={<><Button label="Start building" variant="primary" href="/register" /><Button label="Security model" variant="ghost" href="/security" /></>} />
      <Band tone="muted">
        <SectionHeading eyebrow="Architecture" title="Control plane, build plane, runtime plane" />
        <Grid columns={{ minWidth: 300 }} gap={4}>
          <PlaneCard icon={Scale} name="Control plane" never="Never executes customer code and has no access to a container runtime."
            owns={['Accounts, workspaces and projects', 'Service settings and encrypted variables', 'Deploy history and state machine', 'Plans, quotas and usage']} />
          <PlaneCard icon={Hammer} name="Build plane" never="Runs on worker hosts; customer commands only run inside BuildKit."
            owns={['Repository checkout', 'Runtime detection', 'Image builds with secret-mounted variables', 'Build logs and build minutes']} />
          <PlaneCard icon={Server} name="Runtime plane" never="Each service gets its own network; the control plane is never attached."
            owns={['Hardened containers with fixed limits', 'Health checks before traffic', 'Routing, domains and HTTPS', 'Runtime logs and metrics']} />
        </Grid>
      </Band>
      <Band>
        <SectionHeading title="A deploy, end to end" />
        <FlowDiagram label="Deploy path" nodes={[
          { icon: GitBranch, title: 'Source', detail: 'GitHub App or public Git URL' },
          { icon: Scale, title: 'Queue', detail: 'Control plane records the deploy' },
          { icon: Hammer, title: 'Build', detail: 'Isolated worker + BuildKit' },
          { icon: Box, title: 'Run', detail: 'Hardened container' },
          { icon: Globe, title: 'Route', detail: 'Switched after health check' },
        ]} />
      </Band>
      <Band tone="muted">
        <SectionHeading title="Products" text="Availability is shown honestly. Planned products are documented but cannot be created yet." />
        <List hasDividers>
          {PLATFORM.slice(1).map((p) => (
            <ListItem key={p.href} label={p.title} description={p.description} href={p.href}
              startContent={<Icon icon={p.icon} color="secondary" />}
              endContent={p.availability ? <AvailabilityBadge value={p.availability} /> : undefined} />
          ))}
        </List>
      </Band>
      <Band>
        <SpecTable label="Resources" columns={['Area', 'How Rover handles it']} rows={[
          ['Storage', 'Container filesystems are read-only except a small /tmp. Persistent volumes are planned.'],
          ['Observability', 'Build, deploy and runtime logs; CPU, memory, network, restarts and health every 30 s.'],
          ['Resource management', 'Per-instance memory, CPU and process limits plus monthly instance hours and build minutes, from your plan.'],
          ['Networking', 'Generated hostnames, verified custom domains, HTTPS via Let’s Encrypt when enabled.'],
        ]} />
      </Band>
      <CTABand title="See the platform with your own repository" secondary={{ label: 'Read the docs', href: '/docs' }} />
    </>
  )
}

export function ProductPage() {
  const { slug = '' } = useParams()
  const p = productBySlug(slug)
  usePageMeta(p ? `${p.title} · Platform` : 'Platform', p ? `${p.title} on Rover: ${p.description.toLowerCase()}.` : undefined)
  if (!p) return <Navigate to="/platform" replace />
  return <>{p.body()}</>
}

/* ---- Solutions ----------------------------------------------------------------------------------- */
const SOLUTION_CONTENT: Record<string, { title: string; lead: string; scenario: string; arch: { icon: typeof Server; title: string; detail: string }[];
  points: string[]; fit: [string, string][] }> = {
  startups: {
    title: 'Ship the first version without an ops team', lead: 'Run your API and frontend from Git on day one, keep secrets out of your repository, and see exactly what deployed when.',
    scenario: 'Example: A two-person team with a FastAPI backend, a React frontend and a hosted PostgreSQL.',
    arch: [{ icon: Globe, title: 'app.example.com', detail: 'React web service' }, { icon: Server, title: 'api.example.com', detail: 'FastAPI web service' }, { icon: Database, title: 'PostgreSQL', detail: 'External provider today' }],
    points: ['Push-to-deploy with commit statuses on GitHub', 'Rollback in one click when a release misbehaves', 'Encrypted, write-only secrets', 'Plan limits you can read before you hit them'],
    fit: [['Good fit', 'Web apps, APIs, internal tools'], ['Not yet', 'Managed databases, background workers, autoscaling']],
  },
  developers: {
    title: 'A home for side projects that actually runs', lead: 'Deploy from a public URL in minutes, get a URL to share, and stay inside a free tier that tells you what it covers.',
    scenario: 'Example: A portfolio site plus a small Node API for a weekend project.',
    arch: [{ icon: Globe, title: 'you.example.com', detail: 'Portfolio web service' }, { icon: Server, title: 'api', detail: 'Express web service' }],
    points: ['No GitHub App needed for public repositories', 'Free services may sleep; nothing is promised as always-on', 'Docs and quickstarts for each framework', 'Logs and metrics included'],
    fit: [['Good fit', 'Portfolios, demos, bots with an HTTP endpoint'], ['Not yet', 'Cron jobs and workers']],
  },
  teams: {
    title: 'Shared visibility for engineering teams', lead: 'Projects group services; every deploy, setting change and sign-in is recorded in an audit trail.',
    scenario: 'Example: Three services owned by different engineers inside one workspace.',
    arch: [{ icon: Users, title: 'Workspace', detail: 'Roles: owner, admin, member' }, { icon: Box, title: 'Projects', detail: 'Group services' }, { icon: ScrollText, title: 'Audit log', detail: 'Who did what, when' }],
    points: ['Role checks on every API call', 'Deploy history with the commit and trigger', 'Notifications for deploy results', 'Team invitations are planned'],
    fit: [['Good fit', 'Small teams sharing services'], ['Not yet', 'SSO, invitations UI, fine-grained permissions']],
  },
  production: {
    title: 'What to configure before production traffic', lead: 'Rover gives you health-checked, rollback-able deploys. Production readiness also depends on how the installation is set up.',
    scenario: 'Checklist for a service you intend to rely on.',
    arch: [{ icon: Shield, title: 'Health check', detail: 'A real endpoint, not /' }, { icon: Lock, title: 'HTTPS', detail: 'Custom domain verified' }, { icon: Activity, title: 'Watch', detail: 'Logs and metrics' }],
    points: ['Set a dedicated health check path that checks dependencies', 'Use a paid plan: free services may sleep', 'Keep database credentials as secret variables', 'Know your rollback target before each release'],
    fit: [['Supported', 'Single-instance services with health-checked deploys'], ['Not yet', 'Horizontal scaling, zero-downtime database migrations tooling']],
  },
}

export function SolutionsIndexPage() {
  usePageMeta('Solutions', 'How startups, individual developers and engineering teams use Rover, with example architectures.')
  return (
    <>
      <PageHero eyebrow="Solutions" title="Pick the path that matches your team" lead="Each guide shows an example architecture, what Rover handles today, and what it doesn’t yet." />
      <Band tone="muted">
        <Grid columns={{ minWidth: 260 }} gap={4}>
          {SOLUTIONS.map((s) => (
            <Card key={s.href}><VStack gap={2}><Icon icon={s.icon} color="accent" /><Link href={s.href} weight="semibold">{s.title}</Link><Text type="supporting">{s.description}</Text></VStack></Card>
          ))}
        </Grid>
      </Band>
    </>
  )
}

export function SolutionPage() {
  const { slug = '' } = useParams()
  const c = SOLUTION_CONTENT[slug]
  const nav = SOLUTIONS.find((s) => s.href === `/solutions/${slug}`)
  usePageMeta(nav?.title ?? 'Solutions', c?.lead)
  if (!c || !nav) return <Navigate to="/solutions" replace />
  return (
    <>
      <PageHero eyebrow={nav.title} title={c.title} lead={c.lead}
        actions={<Button label="Start building" variant="primary" href="/register" />} />
      <Band tone="muted">
        <HStack gap={2} vAlign="center"><Heading level={2}>Example architecture</Heading><Badge label="Illustrative" /></HStack>
        <Text color="secondary">{c.scenario}</Text>
        <FlowDiagram label="Example architecture" nodes={c.arch} />
      </Band>
      <Band>
        <Split title="What Rover handles" bullets={c.points}
          aside={<SpecTable label="Fit" columns={['', '']} rows={c.fit} />} />
      </Band>
      <CTABand title="Try it with your own code" secondary={{ label: 'Quickstarts', href: '/quickstarts' }} />
    </>
  )
}

export function CustomersPage() {
  usePageMeta('Customer stories', 'Rover has no published customer stories yet. Example deployment scenarios show common architectures.')
  return (
    <>
      <PageHero eyebrow="Customers" title="No customer stories yet" lead="Rover is early. We will publish stories only with customers’ permission and real data. Until then, here are example scenarios, clearly labelled." />
      <Band tone="muted">
        <Banner status="info" title="Everything below is illustrative" description="These are common application patterns, not customers." />
        <Grid columns={{ minWidth: 300 }} gap={4}>
          {Object.entries(SOLUTION_CONTENT).map(([slug, c]) => (
            <Card key={slug}>
              <VStack gap={2}>
                <Badge label="Example scenario" />
                <Text weight="semibold">{c.scenario.replace(/^Example: /, '')}</Text>
                <Text type="supporting">{c.arch.map((a) => a.detail).join(' · ')}</Text>
                <Link href={`/solutions/${slug}`}>Read the guide</Link>
              </VStack>
            </Card>
          ))}
        </Grid>
      </Band>
      <CTABand title="Running something on Rover?" text="Tell us about it. We’d like to feature real projects with permission."
        primary={{ label: 'Contact us', href: '/contact' }} />
    </>
  )
}

/* ---- Security ------------------------------------------------------------------------------------ */
export function SecurityPage() {
  usePageMeta('Security', 'How Rover isolates customer code, protects secrets and handles access, with implemented and planned controls listed separately.')
  return (
    <>
      <PageHero eyebrow="Security" title="Built on the assumption that code is untrusted"
        lead="Rover runs other people’s code. The design keeps that code away from the systems that hold accounts and secrets, and limits what it can reach." />
      <Band tone="muted">
        <SectionHeading title="Isolation layers" />
        <FlowDiagram label="Security architecture" nodes={[
          { icon: UserCheck, title: 'Identity', detail: 'Sessions, roles, CSRF checks' },
          { icon: Scale, title: 'Control plane', detail: 'No container runtime access' },
          { icon: Hammer, title: 'Build worker', detail: 'BuildKit, non-root builds' },
          { icon: Box, title: 'Container', detail: 'No capabilities, read-only FS' },
          { icon: Network, title: 'Network', detail: 'Per-service, egress filtered' },
        ]} />
      </Band>
      <Band>
        <SectionHeading title="Implemented controls" />
        <FeatureGrid items={[
          { icon: KeyRound, title: 'Authentication', text: 'Argon2 password hashes, HttpOnly session cookies stored as hashes, sessions revoked on password change or reset.' },
          { icon: Users, title: 'Authorization', text: 'Every resource is resolved through workspace membership and role; other workspaces’ IDs return not found.' },
          { icon: GitBranch, title: 'GitHub access', text: 'GitHub App with read-only code access; installation tokens are short-lived and never stored; webhooks are signature-verified.' },
          { icon: FileLock2, title: 'Secrets', text: 'Environment variables encrypted at rest; secret values are write-only, passed to builds as BuildKit secrets and masked in logs.' },
          { icon: Box, title: 'Containers', text: 'All Linux capabilities dropped, no privilege escalation, read-only root filesystem, non-root user, memory, CPU and process limits.' },
          { icon: Network, title: 'Network', text: 'One network per service; the control plane is never attached; a host firewall script blocks metadata and private ranges.' },
          { icon: Cpu, title: 'Resource quotas', text: 'Plan limits block new builds when build minutes or instance hours run out.' },
          { icon: ScrollText, title: 'Audit logging', text: 'Sign-ins, failed sign-ins, deploys, variable changes, domains and admin plan edits are recorded.' },
          { icon: ShieldAlert, title: 'Abuse protection', text: 'Rate limits, a honeypot and optional Turnstile on public forms; verified email required to deploy.' },
        ]} />
      </Band>
      <Band tone="muted">
        <SectionHeading title="Planned controls" text="Listed so you can judge the current state honestly." />
        <SpecTable label="Planned" columns={['Control', 'Status']} rows={[
          ['Sandboxed runtime (gVisor / microVMs) as the default', 'Supported by configuration; not yet default'],
          ['Disk quotas per build and container', 'Planned'],
          ['Single sign-on and team invitations', 'Planned'],
          ['Third-party penetration test', 'Planned'],
        ]} />
        <Text type="supporting">Rover holds no SOC 2, ISO 27001 or HIPAA certification and makes no compliance claims.</Text>
      </Band>
      <Band>
        <Split title="Report a vulnerability" text="We welcome reports. Please give us reasonable time to fix an issue before disclosing it, and don’t access other users’ data."
          bullets={['Include steps to reproduce and the impact you observed.', 'Do not run denial-of-service tests or spam forms.']}
          aside={CONTACT_EMAIL ? <Card><VStack gap={2}><Text weight="semibold">Security contact</Text><Link href={`mailto:${CONTACT_EMAIL}?subject=Security report`}>{CONTACT_EMAIL}</Link></VStack></Card>
            : <Card><VStack gap={2}><Text weight="semibold">Security contact</Text><Link href="/contact">Use the contact form (topic: Security)</Link></VStack></Card>} />
      </Band>
    </>
  )
}

/* ---- About --------------------------------------------------------------------------------------- */
export function AboutPage() {
  usePageMeta('About Rover', 'Rover’s mission and product direction: a practical developer cloud that is honest about what it does.')
  return (
    <>
      <PageHero eyebrow="About" title="A practical place to run code"
        lead="Rover is a developer cloud platform in early development. It takes a repository, builds it in isolation and runs it on a URL, and tells you plainly what it can and can’t do yet." />
      <Band tone="muted" narrow>
        <Heading level={2}>What we believe</Heading>
        <CheckList items={[
          'The dashboard should only show what the platform actually reported. No simulated progress, no invented metrics.',
          'Untrusted code belongs in isolation, away from accounts and secrets.',
          'Limits should be visible before you reach them.',
          'Unfinished features are labelled as planned, not hidden or overstated.',
        ]} />
      </Band>
      <Band narrow>
        <Heading level={2}>Where Rover is going</Heading>
        <List hasDividers>
          {PRODUCTS.filter((p) => p.availability !== 'available').map((p) => (
            <ListItem key={p.slug} label={p.title} description={p.description} href={`/platform/${p.slug}`}
              endContent={<AvailabilityBadge value={p.availability} />} />
          ))}
        </List>
        <Text color="secondary">Progress is published in the <Link href="/changelog">changelog</Link>.</Text>
      </Band>
      <CTABand title="Questions?" primary={{ label: 'Contact us', href: '/contact' }} secondary={{ label: 'Security', href: '/security' }} />
    </>
  )
}

