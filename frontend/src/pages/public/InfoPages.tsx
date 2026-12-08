import { useParams } from 'react-router-dom'
import { poll } from '../../services/polling'
import { useQuery } from '@tanstack/react-query'
import { Banner } from '@astryxdesign/core/Banner'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { Section } from '@astryxdesign/core/Section'
import { Spinner } from '@astryxdesign/core/Spinner'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { PlanCards } from '../../features/PlanCards'
import { get } from '../../services/api'
import { quotaValue } from '../../services/format'
import type { Plan } from '../../types/api'
import { Band, CTABand, FAQ, SpecTable, type Cell } from '../../site/blocks'
import { PageHeader } from '../../components/PageHeader'
import { CONTACT_EMAIL, LAST_UPDATED, LEGAL_ENTITY, PRIVACY, TERMS } from '../../features/legal'
import { usePageMeta } from '../../lib/usePageMeta'

function Page({ children }: { children: React.ReactNode }) {
  return (
    <Section variant="transparent" padding={10}>
      <VStack gap={8} maxWidth={960}>{children}</VStack>
    </Section>
  )
}

export function PricingPage() {
  usePageMeta('Pricing', 'Rover plans and limits, rendered from the live plan configuration: instance hours, build minutes, bandwidth, services and domains.')
  const plans = useQuery({ queryKey: ['plans'], queryFn: () => get<Plan[]>('/api/plans') })
  const data = plans.data ?? []
  const keys = Array.from(new Set(data.flatMap((p) => p.entitlements.map((e) => e.key))))
  const cell = (p: Plan, key: string): Cell => {
    const e = p.entitlements.find((x) => x.key === key)
    if (!e) return 'Not configured'
    if (key === 'sleep_after_idle_minutes') return e.value > 0 ? `After ${e.value} min idle` : 'Never sleeps'
    return quotaValue(e.value, e.unit)
  }
  const label = (key: string) => data.flatMap((p) => p.entitlements).find((e) => e.key === key)?.label ?? key
  const hours = data.find((p) => p.slug === 'free')?.entitlements.find((e) => e.key === 'instance_hours')?.value
  return (
    <>
      <Band>
        <VStack gap={2} maxWidth={720}>
          <Heading level={1}>Pricing</Heading>
          <Text color="secondary" size="lg">Every number on this page comes from the plan configuration the platform enforces. Plans marked “Proposed” cannot be bought yet.</Text>
        </VStack>
        <PlanCards />
        {hours && hours > 0 ? (
          <Text type="supporting">
            Instance hours are shared by every service in a workspace. {hours.toLocaleString('en-US')} hours over a 30-day month is about {(hours / 720).toFixed(1)} services running all month.
          </Text>
        ) : null}
      </Band>
      {data.length ? (
        <Band tone="muted">
          <Heading level={2}>Compare plans</Heading>
          <SpecTable label="Plan comparison" columns={['', ...data.map((p) => p.name)]} rows={[
            ...keys.map((k) => [label(k), ...data.map((p) => cell(p, k))] as Cell[]),
            ['Deploy from Git, rollbacks, logs', ...data.map(() => true)],
            ['Custom domains with HTTPS', ...data.map(() => true)],
            ['GitHub auto-deploy', ...data.map(() => 'With the GitHub App')],
            ['Horizontal scaling', ...data.map(() => false)],
          ]} />
        </Band>
      ) : null}
      <Band narrow>
        <Heading level={2}>What happens at a limit</Heading>
        <Text color="secondary">There are no overage charges. Limits are hard caps: when build minutes or instance hours run out, new deploys are blocked until the next monthly period. Running services keep running. Creating more services or domains than your plan allows is refused. Usage resets at the start of each billing period, and you can watch it on the Usage page.</Text>
        <Heading level={2}>Questions</Heading>
        <FAQ items={[
          ['Is a credit card required for the free plan?', 'No. Payments are not enabled on Rover yet.'],
          ['Are free services always on?', 'No. Free services may sleep after a period of inactivity. Use them for development and hobby projects.'],
          ['How are instance hours counted?', 'Every 30 seconds Rover records how long each running service has been up. The total for the month is shared across your workspace.'],
          ['What counts as a build minute?', 'Time spent building an image, from start to finish, including failed builds.'],
          ['Is bandwidth metered?', 'Yes. Every byte of each request and response that reaches your service through the Rover edge counts, updated about every 30 seconds. Over the limit, new deploys pause until the period resets; running services keep serving.'],
          ['Can I change plans?', 'Only the free plan is available today. Paid plans are proposals and will be announced in the changelog.'],
        ]} />
      </Band>
      <CTABand title="Start on the free plan" text="No credit card. Deploy a public repository in minutes." secondary={{ label: 'Contact us', href: '/contact?topic=sales' }} />
    </>
  )
}

export function StatusPage() {
  usePageMeta('System status', 'Live health checks for the Rover API, database and build queue.')
  const health = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const res = await fetch('/api/status')
      return (await res.json()) as { status: string; checks: Record<string, string> }
    },
    refetchInterval: poll(30_000),
    retry: false,
  })
  return (
    <Page>
      <PageHeader title="System status"
        description="Live checks from this Rover installation's API. Refreshed every 30 seconds." />
      {health.isLoading ? <Spinner size="xl" label="Checking status…" /> : health.error || !health.data ? (
        <Banner status="error" title="The Rover API is not reachable" />
      ) : (
        <VStack gap={3}>
          <Banner status={health.data.status === 'ok' ? 'success' : 'warning'}
            title={health.data.status === 'ok' ? 'All checked systems are operational' : 'Some systems are degraded'} />
          <List hasDividers>
            {Object.entries(health.data.checks).map(([name, state]) => (
              <ListItem key={name} label={name === 'queue' ? 'Build queue' : name === 'database' ? 'Database' : name}
                endContent={
                  <HStack gap={1} vAlign="center">
                    <StatusDot variant={state === 'ok' ? 'success' : 'error'} label={state} />
                    <Text>{state === 'ok' ? 'Operational' : 'Unavailable'}</Text>
                  </HStack>
                } />
            ))}
          </List>
        </VStack>
      )}
    </Page>
  )
}

export function LegalPage() {
  const { doc } = useParams()
  const isPrivacy = doc === 'privacy'
  const title = isPrivacy ? 'Privacy Policy' : 'Terms of Service'
  usePageMeta(title, isPrivacy ? 'How Rover collects, uses and protects personal data, and which cookies it sets.'
    : 'The terms that govern use of the Rover platform, including acceptable use and plan limits.')
  const sections = isPrivacy ? PRIVACY : TERMS
  return (
    <Page>
      <PageHeader title={title} description={`Last updated ${LAST_UPDATED}`} />
      {sections.map((sec) => (
        <VStack key={sec.heading} gap={2}>
          <Heading level={2}>{sec.heading}</Heading>
          {sec.paragraphs.map((para) => <Text key={para.slice(0, 40)} as="p" color="secondary">{para}</Text>)}
        </VStack>
      ))}
      <VStack gap={2}>
        <Heading level={2}>Contact</Heading>
        {CONTACT_EMAIL ? (
          <Text color="secondary">Questions or requests: <Link href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</Link></Text>
        ) : (
          <Text color="secondary">Contact {LEGAL_ENTITY} through the address published with this service.</Text>
        )}
      </VStack>
    </Page>
  )
}
