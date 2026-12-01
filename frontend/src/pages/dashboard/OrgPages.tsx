import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Database, Plus, Workflow, Clock } from 'lucide-react'
import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl'
import { Selector } from '@astryxdesign/core/Selector'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useOrgId, useSession } from '../../app/session'
import { useThemeMode, type ThemeMode } from '../../app/themeMode'
import { Form } from '../../components/Form'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { UsageGrid } from '../../features/UsageMeters'
import { ChangePasswordCard } from '../../features/auth/ChangePasswordCard'
import { DeploymentsTable } from '../../features/service/DeploymentsTable'
import { get, patch } from '../../services/api'
import { quotaValue } from '../../services/format'
import type { Deployment, Domain, GitHubInstallation, GitHubStatus, Service, Usage } from '../../types/api'
import { ServicesTable } from './ProjectsPages'
import { usePageMeta } from '../../hooks/usePageMeta'

export function ServicesPage() {
  usePageMeta('Services')
  const orgId = useOrgId()
  const services = useQuery({ queryKey: ['services', orgId], queryFn: () => get<Service[]>(`/api/orgs/${orgId}/services`),
    refetchInterval: 15_000 })
  return (
    <VStack gap={6}>
      <PageHeader title="Services" description="Web services and static sites in this workspace."
        actions={<Button label="New service" variant="primary" icon={<Icon icon={Plus} />} href="/dashboard/services/new" />} />
      <QueryState query={services}>
        {(rows) => rows.length === 0 ? (
          <EmptyState title="No services yet" description="Deploy a web service or static site from a Git repository."
            actions={<Button label="New service" variant="primary" href="/dashboard/services/new" />} />
        ) : <ServicesTable services={rows} />}
      </QueryState>
    </VStack>
  )
}

const STATUS_FILTERS = ['all', 'live', 'failed', 'building', 'queued', 'cancelled'] as const

export function DeploymentsPage() {
  usePageMeta('Deployments')
  const orgId = useOrgId()
  const [status, setStatus] = useState<string>('all')
  const deploys = useQuery({
    queryKey: ['org-deploys', orgId, status], refetchInterval: 10_000,
    queryFn: () => get<Deployment[]>(`/api/orgs/${orgId}/deploys?limit=100${status === 'all' ? '' : `&status=${status}`}`),
  })
  return (
    <VStack gap={6}>
      <PageHeader title="Deployments" description="Every deploy across the workspace." />
      <Selector label="Status" isLabelHidden width={200} value={status} onChange={(v) => setStatus(v ?? 'all')}
        options={STATUS_FILTERS.map((s) => ({ value: s, label: s === 'all' ? 'All statuses' : s[0].toUpperCase() + s.slice(1) }))} />
      <QueryState query={deploys}>{(rows) => <DeploymentsTable deployments={rows} showService />}</QueryState>
    </VStack>
  )
}

export function DomainsPage() {
  usePageMeta('Domains')
  const orgId = useOrgId()
  const domains = useQuery({ queryKey: ['org-domains', orgId], queryFn: () => get<Domain[]>(`/api/orgs/${orgId}/domains`) })
  return (
    <VStack gap={6}>
      <PageHeader title="Domains" description="Generated service URLs and custom domains. Add custom domains from a service’s Domains tab." />
      <QueryState query={domains}>
        {(rows) => rows.length === 0 ? (
          <EmptyState title="No domains yet" description="Each service gets a generated URL when you create it." />
        ) : (
          <Table<Domain & Record<string, unknown>> idKey="id" data={rows as (Domain & Record<string, unknown>)[]} columns={[
            { key: 'hostname', header: 'Domain', renderCell: (d) => <Text type="code">{d.hostname}</Text> },
            { key: 'service', header: 'Service', renderCell: (d) => <Link href={`/dashboard/services/${d.service_id}?tab=domains`}>{d.service_name}</Link> },
            { key: 'kind', header: 'Type', renderCell: (d) => <Text>{d.kind === 'generated' ? 'Rover URL' : 'Custom'}</Text> },
            { key: 'verified', header: 'Verification', renderCell: (d) => (
              <Badge label={d.verified ? 'Verified' : 'Pending DNS'} variant={d.verified ? 'success' : 'warning'} />) },
            { key: 'cert', header: 'HTTPS', renderCell: (d) => <Text>{d.certificate_status.replace(/_/g, ' ')}</Text> },
          ]} />
        )}
      </QueryState>
    </VStack>
  )
}

export function UsagePage() {
  usePageMeta('Usage & Billing')
  const orgId = useOrgId()
  const usage = useQuery({ queryKey: ['usage', orgId], queryFn: () => get<Usage>(`/api/orgs/${orgId}/usage`), refetchInterval: 60_000 })
  return (
    <VStack gap={6}>
      <PageHeader title="Usage & Billing" />
      <QueryState query={usage}>
        {(u) => (
          <VStack gap={6}>
            <Card>
              <VStack gap={2}>
                <HStack gap={2} vAlign="center">
                  <Heading level={2}>{u.plan.name}</Heading>
                  <Badge label={u.plan.is_available ? 'Current plan' : 'Proposed'} variant="neutral" />
                </HStack>
                <Text color="secondary">{u.plan.description}</Text>
                <Text type="supporting">
                  Billing period <Timestamp value={u.period.start} format="date" /> – <Timestamp value={u.period.end} format="date" />.
                  Usage resets at the start of each period. Instance hours are shared by all services in this workspace.
                </Text>
              </VStack>
            </Card>
            {u.lines.some((l) => l.state === 'exceeded') ? (
              <Banner status="error" title="A plan limit has been reached" description="New deploys are blocked until the limit resets or the plan changes." />
            ) : u.lines.some((l) => l.state === 'warning') ? (
              <Banner status="warning" title="You are close to a plan limit" />
            ) : null}
            <UsageGrid lines={u.lines} />
            <VStack gap={3}>
              <Heading level={2}>Usage history</Heading>
              {u.history.length === 0 ? <Text color="secondary">No metered usage yet.</Text> : (
                <Table<{ id: string; period_start: string; totals: Record<string, number> } & Record<string, unknown>> idKey="id"
                  data={u.history.map((h) => ({ ...h, id: h.period_start }))} columns={[
                    { key: 'period_start', header: 'Period', renderCell: (h) => <Timestamp value={h.period_start} format="date" /> },
                    { key: 'instance_hours', header: 'Instance hours', align: 'end',
                      renderCell: (h) => <Text hasTabularNumbers>{h.totals.instance_hours ?? 0}</Text> },
                    { key: 'build_minutes', header: 'Build minutes', align: 'end',
                      renderCell: (h) => <Text hasTabularNumbers>{h.totals.build_minutes ?? 0}</Text> },
                  ]} />
              )}
            </VStack>
            <Text type="supporting">
              Payments are not enabled on this installation. Paid plans are proposals and cannot be purchased yet.
              {u.plan.entitlements.length ? ` RAM per instance: ${quotaValue(u.plan.entitlements.find((e) => e.key === 'ram_mb_per_instance')?.value ?? 0, 'MB')}.` : ''}
            </Text>
          </VStack>
        )}
      </QueryState>
    </VStack>
  )
}

function GitHubSettings() {
  const orgId = useOrgId()
  const status = useQuery({ queryKey: ['github-status', orgId], queryFn: () => get<GitHubStatus>(`/api/github/status?org_id=${orgId}`) })
  const installs = useQuery({ queryKey: ['installations', orgId], enabled: !!status.data?.configured,
    queryFn: () => get<GitHubInstallation[]>(`/api/orgs/${orgId}/github/installations`) })
  return (
    <Card>
      <VStack gap={3}>
        <Heading level={3}>GitHub</Heading>
        <QueryState query={status}>
          {(s) => !s.configured ? (
            <VStack gap={3}>
              <Banner status="warning" title="The GitHub App is not configured on this installation"
                description="Deploys from public Git URLs still work. To deploy private repositories and enable auto-deploy, an administrator must register a GitHub App and set the missing variables." />
              <MetadataList label={{ position: 'start', width: 200 }}>
                <MetadataListItem label="Missing variables"><Text type="code">{s.missing.join(', ')}</Text></MetadataListItem>
                <MetadataListItem label="Webhook URL"><Text type="code">{s.webhook_url}</Text></MetadataListItem>
                <MetadataListItem label="Setup URL"><Text type="code">{s.setup_url}</Text></MetadataListItem>
                <MetadataListItem label="Permissions"><Text>Contents: read · Metadata: read · Commit statuses: read & write</Text></MetadataListItem>
                <MetadataListItem label="Events"><Text>Push, Installation</Text></MetadataListItem>
              </MetadataList>
            </VStack>
          ) : (
            <VStack gap={3}>
              {installs.data?.length ? (
                <List hasDividers>
                  {installs.data.map((i) => <ListItem key={i.id} label={i.account_login}
                    description={`${i.account_type}${i.suspended ? ' · suspended' : ''}`} />)}
                </List>
              ) : <Text color="secondary">No GitHub accounts connected yet.</Text>}
              {s.install_url ? <HStack><Button label="Connect GitHub account" href={s.install_url} /></HStack> : null}
            </VStack>
          )}
        </QueryState>
      </VStack>
    </Card>
  )
}

export function SettingsPage() {
  usePageMeta('Settings')
  const { me, org, refresh } = useSession()
  const { mode, setMode } = useThemeMode()
  const [name, setName] = useState(org?.name ?? '')
  const qc = useQueryClient()
  const rename = useMutation({
    mutationFn: () => patch(`/api/orgs/${org?.id}`, { name }),
    onSuccess: () => { void refresh(); void qc.invalidateQueries() },
  })
  const canEdit = org?.role === 'owner' || org?.role === 'admin'
  return (
    <VStack gap={6} maxWidth={760}>
      <PageHeader title="Settings" />
      <Card>
        <VStack gap={3}>
          <Heading level={3}>Account</Heading>
          <MetadataList label={{ position: 'start', width: 160 }}>
            <MetadataListItem label="Email"><Text>{me?.user.email}</Text></MetadataListItem>
            <MetadataListItem label="Email verified"><Text>{me?.user.email_verified ? 'Yes' : 'No'}</Text></MetadataListItem>
            <MetadataListItem label="Member since">{me ? <Timestamp value={me.user.created_at} format="date" /> : <Text>—</Text>}</MetadataListItem>
          </MetadataList>
        </VStack>
      </Card>
      <ChangePasswordCard />
      <Card>
        <Form onSubmit={() => canEdit && name.trim() && rename.mutate()} gap={3}>
          <Heading level={3}>Workspace</Heading>
          <TextInput label="Workspace name" value={name} onChange={setName} width="100%" isDisabled={!canEdit}
            disabledMessage="Only owners and admins can rename the workspace" />
          <Text type="supporting">Your role: {org?.role}</Text>
          {canEdit ? <HStack><Button type="submit" label="Save" isLoading={rename.isPending} isDisabled={!name.trim() || name === org?.name} /></HStack> : null}
        </Form>
      </Card>
      <Card>
        <VStack gap={3}>
          <Heading level={3}>Appearance</Heading>
          <SegmentedControl label="Theme" value={mode} onChange={(v) => setMode(v as ThemeMode)}>
            <SegmentedControlItem value="light" label="Light" />
            <SegmentedControlItem value="dark" label="Dark" />
            <SegmentedControlItem value="system" label="System" />
          </SegmentedControl>
        </VStack>
      </Card>
      <GitHubSettings />
      {me?.user.is_admin ? (
        <Card>
          <VStack gap={2}>
            <Heading level={3}>Administration</Heading>
            <Text color="secondary">Manage deployment regions, defaults and worker availability.</Text>
            <HStack><Button label="Manage regions" href="/dashboard/admin/regions" /></HStack>
          </VStack>
        </Card>
      ) : null}
    </VStack>
  )
}

const UNAVAILABLE = {
  databases: { title: 'Databases', icon: Database,
    text: 'Managed PostgreSQL is planned. It is not available on this installation yet, so there is nothing to create here.' },
  workers: { title: 'Background Workers', icon: Workflow,
    text: 'Background workers (long-running processes without a public URL) are planned and not available yet.' },
  cron: { title: 'Cron Jobs', icon: Clock,
    text: 'Scheduled jobs are planned and not available yet.' },
}

export function NotAvailablePage({ kind }: { kind: keyof typeof UNAVAILABLE }) {
  usePageMeta(UNAVAILABLE[kind].title)
  const info = UNAVAILABLE[kind]
  return (
    <VStack gap={6}>
      <PageHeader title={info.title} />
      <EmptyState icon={<Icon icon={info.icon} size="lg" />} title="Not available yet" description={info.text}
        actions={<Button label="Deploy a web service instead" href="/dashboard/services/new" />} />
    </VStack>
  )
}
