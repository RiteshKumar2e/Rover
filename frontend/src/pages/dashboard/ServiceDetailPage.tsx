import { useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { ExternalLink, Play, RotateCw, Rocket, Square } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { ProgressBar } from '@astryxdesign/core/ProgressBar'
import { Switch } from '@astryxdesign/core/Switch'
import { Tab, TabList } from '@astryxdesign/core/TabList'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { Form } from '../../components/Form'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { DeployStatusLabel, ServiceStatusLabel } from '../../components/Status'
import { LogViewer } from '../../features/logs/LogViewer'
import { regionLabel, useRegions } from '../../features/regions'
import { DeploymentsTable } from '../../features/service/DeploymentsTable'
import { DomainsPanel } from '../../features/service/DomainsPanel'
import { EnvTab } from '../../features/service/EnvTab'
import { useDeploys, useService, useServiceAction } from '../../features/service/hooks'
import { ApiError, del, get, patch, post } from '../../services/api'
import { bytes, shortSha } from '../../services/format'
import type { Metrics, OverridableField, Service } from '../../types/api'
import { Code } from '@astryxdesign/core/Code'
import { Table } from '@astryxdesign/core/Table'
import { DetectionSummary } from '../../features/buildConfig'
import { runtimeLabel, suggestedValue } from '../../features/buildConfigModel'
import { usePageMeta } from '../../hooks/usePageMeta'

const TABS = ['overview', 'deployments', 'logs', 'environment', 'domains', 'metrics', 'settings'] as const
type TabKey = (typeof TABS)[number]

function OverviewTab({ svc, onLogs }: { svc: Service; onLogs: () => void }) {
  const deploys = useDeploys(svc.id)
  const latest = deploys.data?.[0]
  const current = deploys.data?.find((d) => d.id === svc.current_deployment_id)
  return (
    <VStack gap={4}>
      {latest && latest.status === 'failed' ? (
        <Banner status="error" title="The latest deploy failed"
          description={latest.error_message ?? undefined}
          endContent={<Button label="View logs" size="sm" onClick={onLogs} />} />
      ) : null}
      <Grid columns={{ minWidth: 320 }} gap={4}>
        <Card>
          <VStack gap={3}>
            <Heading level={3}>Service</Heading>
            <MetadataList label={{ position: 'start', width: 140 }}>
              <MetadataListItem label="Status"><ServiceStatusLabel status={svc.status} /></MetadataListItem>
              <MetadataListItem label="URL">
                {svc.status === 'live' ? <Link href={svc.url} isExternalLink>{svc.url}</Link> : <Text color="secondary">{svc.url}</Text>}
              </MetadataListItem>
              <MetadataListItem label="Runtime"><Text>{svc.config?.runtime === 'auto' ? 'Auto-detect' : runtimeLabel(svc.config?.runtime ?? '')}</Text></MetadataListItem>
              <MetadataListItem label="Region"><RegionName id={svc.region} /></MetadataListItem>
              <MetadataListItem label="Instance"><Text>{svc.instance_type}</Text></MetadataListItem>
              {svc.container_started_at && svc.status === 'live' ? (
                <MetadataListItem label="Running since"><Timestamp value={svc.container_started_at} format="relative" /></MetadataListItem>
              ) : null}
            </MetadataList>
          </VStack>
        </Card>
        <Card>
          <VStack gap={3}>
            <Heading level={3}>Source</Heading>
            <MetadataList label={{ position: 'start', width: 140 }}>
              <MetadataListItem label="Repository">
                {svc.repository ? <Link href={svc.repository.url} isExternalLink>{svc.repository.repo_full_name}</Link> : <Text>—</Text>}
              </MetadataListItem>
              <MetadataListItem label="Branch"><Text type="code">{svc.repository?.branch}</Text></MetadataListItem>
              <MetadataListItem label="Auto-deploy">
                <Text>{svc.repository?.provider === 'github_app' ? (svc.auto_deploy ? 'On push' : 'Off') : 'Not available for public Git URLs'}</Text>
              </MetadataListItem>
              <MetadataListItem label="Current deploy">
                {current ? <HStack gap={2}><DeployStatusLabel status={current.status} /><Text type="code">{shortSha(current.commit_sha)}</Text></HStack>
                  : <Text color="secondary">None yet</Text>}
              </MetadataListItem>
            </MetadataList>
          </VStack>
        </Card>
      </Grid>
    </VStack>
  )
}

function RegionName({ id }: { id: string }) {
  const regions = useRegions()
  const r = regions.data?.regions.find((x) => x.id === id)
  return <Text>{r ? `${regionLabel(r)} (${r.provider_region_id || r.id})` : id}</Text>
}

function MetricsTab({ serviceId }: { serviceId: string }) {
  const metrics = useQuery({ queryKey: ['metrics', serviceId], refetchInterval: 30_000,
    queryFn: () => get<Metrics>(`/api/services/${serviceId}/metrics?hours=1`) })
  return (
    <QueryState query={metrics}>
      {(m) => !m.available || !m.latest ? (
        <EmptyState title="No metrics yet" description={m.reason ?? 'Metrics appear while the service runs.'} />
      ) : (
        <VStack gap={4}>
          <Grid columns={{ minWidth: 220 }} gap={4}>
            <Card><VStack gap={1}><Text type="supporting">CPU</Text>
              <Text size="2xl" weight="semibold" hasTabularNumbers>{m.latest.cpu_percent?.toFixed(1) ?? '—'}%</Text></VStack></Card>
            <Card><VStack gap={2}><Text type="supporting">Memory</Text>
              <Text size="2xl" weight="semibold" hasTabularNumbers>{bytes(m.latest.memory_bytes)}</Text>
              {m.latest.memory_bytes && m.latest.memory_limit_bytes ? (
                <ProgressBar label="Memory used" isLabelHidden value={m.latest.memory_bytes} max={m.latest.memory_limit_bytes}
                  variant={m.latest.memory_bytes / m.latest.memory_limit_bytes > 0.85 ? 'warning' : 'accent'} />
              ) : null}
              <Text type="supporting">of {bytes(m.latest.memory_limit_bytes)}</Text></VStack></Card>
            <Card><VStack gap={1}><Text type="supporting">Network (since start)</Text>
              <Text size="lg" weight="semibold" hasTabularNumbers>↓ {bytes(m.latest.net_rx_bytes)} · ↑ {bytes(m.latest.net_tx_bytes)}</Text></VStack></Card>
            <Card><VStack gap={1}><Text type="supporting">Restarts</Text>
              <Text size="2xl" weight="semibold" hasTabularNumbers>{m.latest.restart_count ?? '—'}</Text></VStack></Card>
            <Card><VStack gap={1}><Text type="supporting">Health check</Text>
              <Text size="lg" weight="semibold">{m.latest.healthy === null ? 'Not running' : m.latest.healthy ? 'Passing' : 'Failing'}</Text></VStack></Card>
            <Card><VStack gap={1}><Text type="supporting">Uptime</Text>
              {m.uptime_since ? <Timestamp value={m.uptime_since} format="relative" type="large" color="primary" /> : <Text>—</Text>}</VStack></Card>
          </Grid>
          <Text type="supporting">
            Last sample <Timestamp value={m.latest.ts} format="relative" />. {m.samples.length} samples in the last hour,
            collected every 30 seconds from the container runtime.
          </Text>
        </VStack>
      )}
    </QueryState>
  )
}

const SUGGESTABLE: { field: OverridableField; label: string }[] = [
  { field: 'runtime', label: 'Runtime' },
  { field: 'build_command', label: 'Build command' },
  { field: 'start_command', label: 'Start command' },
  { field: 'publish_directory', label: 'Publish directory' },
  { field: 'port', label: 'Port' },
]

type SuggestionRow = { id: string; field: OverridableField; label: string; current: string; suggested: string; overridden: boolean } & Record<string, unknown>

/** Latest detection for this service and how each setting relates to it. Applying is always explicit. */
function BuildConfigCard({ svc }: { svc: Service }) {
  const qc = useQueryClient()
  const cfg = svc.config
  const apply = useMutation({
    mutationFn: (fields: OverridableField[]) => post<Service>(`/api/services/${svc.id}/config/apply-suggestion`, { fields }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['service', svc.id] }),
  })
  if (!cfg) return null
  const det = cfg.detection
  const sameRuntime = det && (det.runtime === cfg.runtime || cfg.runtime === 'auto')
  const rows: SuggestionRow[] = !det ? [] : SUGGESTABLE
    .filter(({ field }) => field === 'runtime' || sameRuntime)
    .map(({ field, label }) => ({
      id: field, field, label,
      current: field === 'port' ? String(cfg.port) : String(cfg[field] ?? ''),
      suggested: suggestedValue(det, field),
      overridden: cfg.overridden_fields.includes(field),
    }))
    .filter((r) => r.field !== 'publish_directory' || cfg.runtime === 'static' || r.suggested)
  const differing = rows.filter((r) => r.current !== r.suggested)
  return (
    <Card>
      <VStack gap={3}>
        <Heading level={3}>Build configuration</Heading>
        {!det ? (
          <Text color="secondary">No detection yet. Rover inspects the repository on each build{svc.repository?.provider === 'github_app' ? ' and after each push' : ''}.</Text>
        ) : (
          <>
            <Text type="supporting">
              Detected from commit <Text type="code">{shortSha(cfg.detected_commit_sha)}</Text>
              {cfg.detected_at ? <> · <Timestamp value={cfg.detected_at} format="relative" /></> : null}.
              Fields you set yourself are never changed automatically.
            </Text>
            <DetectionSummary detection={det} />
            {apply.error ? <Banner status="error" title={apply.error instanceof ApiError ? apply.error.message : 'Could not apply'} /> : null}
            <Table<SuggestionRow> idKey="id" data={rows} density="compact" columns={[
              { key: 'label', header: 'Setting', renderCell: (r) => <Text weight="semibold">{r.label}</Text> },
              { key: 'current', header: 'Current', renderCell: (r) => (
                <VStack gap={0.5}>
                  {r.current ? <Code>{r.field === 'runtime' ? runtimeLabel(r.current) : r.current}</Code> : <Text color="secondary">empty</Text>}
                  <Text type="supporting">{r.overridden ? 'Your override' : r.current === r.suggested ? 'Suggested' : 'Not overridden'}</Text>
                </VStack>) },
              { key: 'suggested', header: 'Suggested', renderCell: (r) => (
                r.suggested ? <Code>{r.field === 'runtime' ? runtimeLabel(r.suggested) : r.suggested}</Code> : <Text color="secondary">empty</Text>) },
              { key: 'action', header: '', renderCell: (r) => (
                r.current === r.suggested ? null
                  : <Button label="Use suggestion" size="sm" isLoading={apply.isPending && apply.variables?.includes(r.field)}
                    onClick={() => apply.mutate([r.field])} />) },
            ]} />
            {differing.length > 1 ? (
              <HStack hAlign="end">
                <Button label="Use all suggestions" size="sm" variant="secondary" isLoading={apply.isPending}
                  onClick={() => apply.mutate(differing.map((r) => r.field))} />
              </HStack>
            ) : null}
          </>
        )}
      </VStack>
    </Card>
  )
}

const settingsSchema = z.object({
  name: z.string().min(1, 'Required').max(120),
  branch: z.string().min(1, 'Required').max(255),
  root_directory: z.string().max(255),
  build_command: z.string().max(2000).refine((v) => !v.includes('\n'), 'Single line'),
  start_command: z.string().max(2000).refine((v) => !v.includes('\n'), 'Single line'),
  publish_directory: z.string().max(255),
  port: z.coerce.number().int().min(1).max(65535),
  health_check_path: z.string().startsWith('/', 'Must start with /'),
  auto_deploy: z.boolean(),
})
type SettingsValues = z.infer<typeof settingsSchema>

function SettingsTab({ svc }: { svc: Service }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [confirmText, setConfirmText] = useState('')
  const cfg = svc.config
  const form = useForm<SettingsValues>({
    resolver: zodResolver(settingsSchema) as never,
    defaultValues: {
      name: svc.name, branch: svc.repository?.branch ?? 'main', root_directory: cfg?.root_directory ?? '',
      build_command: cfg?.build_command ?? '', start_command: cfg?.start_command ?? '',
      publish_directory: cfg?.publish_directory ?? '', port: cfg?.port ?? 10000,
      health_check_path: cfg?.health_check_path ?? '/', auto_deploy: svc.auto_deploy,
    },
  })
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    try {
      // Send only what changed: every config field sent becomes one of the user's overrides.
      const dirty = form.formState.dirtyFields as Partial<Record<keyof SettingsValues, boolean>>
      const body = Object.fromEntries(Object.entries(values).filter(([k]) => dirty[k as keyof SettingsValues]))
      await patch(`/api/services/${svc.id}`, body)
      form.reset(values)
      setSaved(true)
      void qc.invalidateQueries({ queryKey: ['service', svc.id] })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not save')
    }
  })
  const remove = useMutation({
    mutationFn: () => del(`/api/services/${svc.id}`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['services'] })
      navigate('/dashboard/services')
    },
  })
  const text = (name: keyof SettingsValues, label: string, description?: string) => (
    <Controller control={form.control} name={name} render={({ field, fieldState }) => (
      <TextInput label={label} description={description} value={String(field.value ?? '')} onChange={field.onChange}
        width="100%" status={fieldState.error ? { type: 'error', message: fieldState.error.message } : undefined} />
    )} />
  )
  return (
    <VStack gap={6} maxWidth={720}>
      <BuildConfigCard svc={svc} />
      <Card>
        <Form onSubmit={submit}>
          <Heading level={3}>Build & deploy</Heading>
          {error ? <Banner status="error" title={error} /> : null}
          {saved ? <Banner status="success" title="Saved" description="Settings apply to the next deploy." /> : null}
          {text('name', 'Name')}
          {text('branch', 'Branch')}
          {text('root_directory', 'Root directory', 'Leave empty for the repository root')}
          {text('build_command', 'Build command', 'Changing a command makes it your override; suggestions never replace it')}
          {svc.config?.runtime !== 'static' ? text('start_command', 'Start command') : null}
          {svc.config?.runtime === 'static' || svc.kind === 'static_site' ? text('publish_directory', 'Publish directory') : null}
          {text('port', 'Port', 'Your app must listen on this port (also provided as $PORT)')}
          {text('health_check_path', 'Health check path')}
          {svc.repository?.provider === 'github_app' ? (
            <Controller control={form.control} name="auto_deploy" render={({ field }) => (
              <Switch label="Auto-deploy on push" value={Boolean(field.value)} onChange={field.onChange} />
            )} />
          ) : null}
          <Button type="submit" label="Save changes" variant="primary" isLoading={form.formState.isSubmitting} />
        </Form>
      </Card>
      <Card>
        <VStack gap={3}>
          <Heading level={3}>Delete service</Heading>
          <Text color="secondary">Stops the running container and removes the service, its routes and domains. Deploy history is kept for audit.</Text>
          <Button label="Delete service" variant="destructive" onClick={() => setConfirmOpen(true)} />
        </VStack>
      </Card>
      <Dialog isOpen={confirmOpen} onOpenChange={setConfirmOpen} purpose="form" width={440}>
        <DialogHeader title={`Delete ${svc.name}?`} onOpenChange={setConfirmOpen} />
        <VStack gap={4} padding={4}>
          <Text>Type <Text type="code">{svc.slug}</Text> to confirm.</Text>
          <TextInput label="Service slug" isLabelHidden value={confirmText} onChange={setConfirmText} width="100%" />
          {remove.error ? <Banner status="error" title={(remove.error as Error).message} /> : null}
          <HStack gap={2} hAlign="end">
            <Button label="Cancel" onClick={() => setConfirmOpen(false)} />
            <Button label="Delete" variant="destructive" isDisabled={confirmText !== svc.slug}
              isLoading={remove.isPending} onClick={() => remove.mutate()} />
          </HStack>
        </VStack>
      </Dialog>
    </VStack>
  )
}

export function ServiceDetailPage() {
  const { serviceId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const tab = (TABS.includes(params.get('tab') as TabKey) ? params.get('tab') : 'overview') as TabKey
  const service = useService(serviceId)
  const deploys = useDeploys(serviceId)
  const action = useServiceAction(serviceId)
  const [logDeploy, setLogDeploy] = useState<string | null>(params.get('deploy'))
  const setTab = (t: string) => setParams((p) => { p.set('tab', t); return p }, { replace: true })
  const openLogs = (id?: string) => {
    if (id) setLogDeploy(id)
    setTab('logs')
  }

  usePageMeta(`${service.data?.name ?? 'Service'}${tab === 'overview' ? '' : ` · ${tab[0].toUpperCase()}${tab.slice(1)}`}`)
  return (
    <QueryState query={service} rows={4}>
      {(svc) => (
        <VStack gap={5}>
          <PageHeader
            title={svc.name}
            meta={<HStack gap={3} vAlign="center" wrap="wrap"><ServiceStatusLabel status={svc.status} />
              <Text type="supporting">{svc.repository?.repo_full_name} · {svc.repository?.branch}</Text></HStack>}
            actions={
              <>
                {svc.status === 'live' ? <Button label="Open" href={svc.url} target="_blank" rel="noopener noreferrer"
                  icon={<Icon icon={ExternalLink} />} /> : null}
                {svc.status === 'stopped' ? (
                  <Button label="Start" icon={<Icon icon={Play} />} isLoading={action.isPending}
                    onClick={() => action.mutate({ path: `/api/services/${svc.id}/start`, success: 'Start requested' })} />
                ) : svc.current_deployment_id && (svc.status === 'live' || svc.status === 'failed') ? (
                  <>
                    <Button label="Restart" icon={<Icon icon={RotateCw} />} isLoading={action.isPending}
                      onClick={() => action.mutate({ path: `/api/services/${svc.id}/restart`, success: 'Restart requested' })} />
                    <Button label="Stop" icon={<Icon icon={Square} />}
                      onClick={() => action.mutate({ path: `/api/services/${svc.id}/stop`, success: 'Stop requested' })} />
                  </>
                ) : null}
                <Button label="Manual deploy" variant="primary" icon={<Icon icon={Rocket} />} isLoading={action.isPending}
                  onClick={() => action.mutate({ path: `/api/services/${svc.id}/deploys`, success: 'Deploy queued' })} />
              </>
            }
          />
          <TabList value={tab} onChange={setTab} hasDivider>
            <Tab value="overview" label="Overview" />
            <Tab value="deployments" label="Deployments" />
            <Tab value="logs" label="Logs" />
            <Tab value="environment" label="Environment" />
            <Tab value="domains" label="Domains" />
            <Tab value="metrics" label="Metrics" />
            <Tab value="settings" label="Settings" />
          </TabList>
          {tab === 'overview' ? <OverviewTab svc={svc} onLogs={() => openLogs(deploys.data?.[0]?.id)} /> : null}
          {tab === 'deployments' ? (
            <QueryState query={deploys}>
              {(rows) => <DeploymentsTable deployments={rows} currentId={svc.current_deployment_id} onLogs={openLogs} />}
            </QueryState>
          ) : null}
          {tab === 'logs' ? <LogViewer key={logDeploy ?? 'latest'} serviceId={svc.id} initialDeploymentId={logDeploy} /> : null}
          {tab === 'environment' ? <EnvTab serviceId={svc.id} /> : null}
          {tab === 'domains' ? <DomainsPanel serviceId={svc.id} /> : null}
          {tab === 'metrics' ? <MetricsTab serviceId={svc.id} /> : null}
          {tab === 'settings' ? <SettingsTab key={svc.updated_at} svc={svc} /> : null}
        </VStack>
      )}
    </QueryState>
  )
}
