import { Navigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useSession } from '../../app/session'
import { poll } from '../../services/polling'
import { Banner } from '@astryxdesign/core/Banner'
import { Card } from '@astryxdesign/core/Card'
import { Code } from '@astryxdesign/core/Code'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { Link } from '@astryxdesign/core/Link'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { Table, proportional } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { StatusLabel } from '../../components/Status'
import { usePageMeta } from '../../hooks/usePageMeta'
import { get } from '../../services/api'
import { bytes } from '../../services/format'
import { notFuture } from '../../services/polling'

interface WorkerInfo {
  region: string
  host: string | null
  seconds_left: number
  docker?: boolean
  docker_version?: string | null
  memory_total_bytes?: number | null
  cpus?: number | null
  containers_running?: number | null
  service_containers?: number | null
  tunnel_containers?: number | null
  build_slots?: number
  builds_running?: number
  error?: string | null
  at?: string
}

interface InfraStatus {
  generated_at: string
  environment: string
  database: { ok: boolean; kind: string | null; host: string | null; latency_ms: number | null; migration: string | null; error: string | null }
  queue: { ok: boolean; error: string | null }
  workers: WorkerInfo[]
  jobs: { queued: number; running: number }
  app_tunnel: { running: boolean; kind?: 'quick' | 'named' | null; url: string | null; error: string | null }
  beta: { signup_restricted: boolean; trusted_repos_only: boolean; repository_policy?: 'authorized' | 'allowlist'; service_tunnels: boolean; max_concurrent_builds: number; build_timeout_seconds: number }
}

type WorkerRow = WorkerInfo & { id: string } & Record<string, unknown>

/** What is actually running on the machine that hosts Rover. Every value is measured on request. */
export function InfrastructurePage() {
  usePageMeta('Infrastructure')
  const { me } = useSession()
  const status = useQuery({ queryKey: ['infrastructure'], queryFn: () => get<InfraStatus>('/api/infrastructure'),
    enabled: !!me?.user.is_admin,
    refetchInterval: poll(15_000) })
  if (me && !me.user.is_admin) return <Navigate to="/dashboard" replace />
  return (
    <VStack gap={6} maxWidth={1100}>
      <PageHeader title="Infrastructure" description="Live status of the machine and services that run Rover. Refreshes every 15 seconds."
        breadcrumbs={[{ label: 'Workspace', href: '/dashboard' }, { label: 'Infrastructure' }]} />
      <QueryState query={status}>
        {(s) => {
          const docker = s.workers.find((w) => w.docker)
          return (
            <VStack gap={5}>
              {!s.queue.ok ? <Banner status="error" title="The job queue is unreachable" description={s.queue.error ?? undefined} /> : null}
              {s.queue.ok && s.workers.length === 0 ? (
                <Banner status="error" title="No Rover worker is online"
                  description="Deploys are refused until a worker sends heartbeats. Start Rover with scripts\start-rover.ps1, or check that Docker Desktop is running." />
              ) : null}
              {!s.beta.signup_restricted ? (
                <Banner status="info" title="Open sign-up"
                  description={`Anyone with the URL can create an account and build public repositories or repositories their own GitHub connection grants. ${s.beta.trusted_repos_only ? 'Builds are limited to TRUSTED_REPOS (REPOSITORY_POLICY=allowlist).' : 'Set SIGNUP_ALLOWLIST to invite-only, or REPOSITORY_POLICY=allowlist with TRUSTED_REPOS to restrict what can be built.'}`} />
              ) : null}
              <Grid columns={{ minWidth: 300, max: 3 }} gap={4}>
                <Card>
                  <VStack gap={2}>
                    <Heading level={3}>Database</Heading>
                    <StatusLabel variant={s.database.ok ? 'success' : 'error'}
                      label={s.database.ok ? (s.database.kind === 'turso' ? 'Turso connected' : 'Test database') : 'Unreachable'} />
                    <MetadataList label={{ position: 'start', width: 100 }}>
                      <MetadataListItem label="Host"><Text type="code">{s.database.host ?? '—'}</Text></MetadataListItem>
                      <MetadataListItem label="Latency"><Text hasTabularNumbers>{s.database.latency_ms != null ? `${s.database.latency_ms} ms` : '—'}</Text></MetadataListItem>
                      <MetadataListItem label="Schema"><Text type="code">{s.database.migration ?? 'not managed by Alembic'}</Text></MetadataListItem>
                    </MetadataList>
                    {s.database.error ? <Text type="supporting">{s.database.error}</Text> : null}
                  </VStack>
                </Card>
                <Card>
                  <VStack gap={2}>
                    <Heading level={3}>Build queue</Heading>
                    <StatusLabel variant={s.queue.ok ? 'success' : 'error'} label={s.queue.ok ? 'Redis connected' : 'Unreachable'} />
                    <MetadataList label={{ position: 'start', width: 140 }}>
                      <MetadataListItem label="Jobs waiting"><Text hasTabularNumbers>{s.jobs.queued}</Text></MetadataListItem>
                      <MetadataListItem label="Jobs running"><Text hasTabularNumbers>{s.jobs.running}</Text></MetadataListItem>
                      <MetadataListItem label="Parallel builds"><Text hasTabularNumbers>{s.beta.max_concurrent_builds}</Text></MetadataListItem>
                      <MetadataListItem label="Build time limit"><Text hasTabularNumbers>{Math.round(s.beta.build_timeout_seconds / 60)} min</Text></MetadataListItem>
                    </MetadataList>
                  </VStack>
                </Card>
                <Card>
                  <VStack gap={2}>
                    <Heading level={3}>Public access</Heading>
                    <StatusLabel variant={s.app_tunnel.url ? 'success' : 'neutral'}
                      label={s.app_tunnel.url ? (s.app_tunnel.kind === 'named' ? 'Cloudflare Tunnel connected' : 'Cloudflare Quick Tunnel up') : 'No public URL'} />
                    {s.app_tunnel.url ? <Link href={s.app_tunnel.url} isExternalLink>{s.app_tunnel.url.replace('https://', '')}</Link>
                      : <Text type="supporting">{s.app_tunnel.error}</Text>}
                    <Text type="supporting">
                      Quick Tunnel URLs are temporary and change when the tunnel restarts. Service URLs: {s.beta.service_tunnels
                        ? 'each live service gets its own temporary tunnel.' : 'per-service tunnels are off (SERVICE_TUNNELS).'}
                    </Text>
                  </VStack>
                </Card>
              </Grid>
              <VStack gap={3}>
                <Heading level={3}>Workers</Heading>
                {s.workers.length === 0 ? <Text color="secondary">No worker heartbeats.</Text> : (
                  <Table<WorkerRow> idKey="id" density="compact"
                    data={s.workers.map((w) => ({ ...w, id: `${w.region}:${w.host}` })) as WorkerRow[]} columns={[
                      { key: 'host', width: proportional(1, { minWidth: 160 }), header: 'Worker', renderCell: (w) => (
                        <VStack gap={0.5}><Text weight="semibold">{w.region}</Text><Code>{w.host ?? '—'}</Code></VStack>) },
                      { key: 'docker', width: proportional(1, { minWidth: 160 }), header: 'Docker', renderCell: (w) => (
                        w.docker === undefined ? <Text color="secondary">Old worker version</Text>
                          : <StatusLabel variant={w.docker ? 'success' : 'error'} label={w.docker ? `Engine ${w.docker_version}` : (w.error ?? 'Unreachable')} />) },
                      { key: 'memory_total_bytes', width: proportional(1, { minWidth: 150 }), header: 'Resources', renderCell: (w) => (
                        <Text hasTabularNumbers>{w.memory_total_bytes ? `${bytes(w.memory_total_bytes)} RAM · ${w.cpus} CPUs` : '—'}</Text>) },
                      { key: 'containers_running', width: proportional(1, { minWidth: 220 }), header: 'Containers', renderCell: (w) => (
                        <Text hasTabularNumbers>{w.containers_running ?? '—'} running · {w.service_containers ?? '—'} services · {w.tunnel_containers ?? '—'} tunnels</Text>) },
                      { key: 'builds_running', width: proportional(1, { minWidth: 90 }), header: 'Builds', renderCell: (w) => (
                        <Text hasTabularNumbers>{w.builds_running ?? 0} of {w.build_slots ?? 1}</Text>) },
                      { key: 'at', width: proportional(1, { minWidth: 130 }), header: 'Last heartbeat', renderCell: (w) => (
                        w.at ? <Timestamp value={notFuture(w.at) as string} format="relative" /> : <Text color="secondary">—</Text>) },
                    ]} />
                )}
                {docker?.memory_total_bytes ? (
                  <Text type="supporting">
                    Memory is what Docker Desktop's WSL2 VM can use, not free memory; free memory is not measured reliably from inside Docker.
                  </Text>
                ) : null}
              </VStack>
              <Text type="supporting">Measured <Timestamp value={notFuture(s.generated_at) as string} format="relative" /> · environment {s.environment}</Text>
            </VStack>
          )
        }}
      </QueryState>
    </VStack>
  )
}
