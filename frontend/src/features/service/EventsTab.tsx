import { useMemo, useState } from 'react'
import { poll } from '../../services/polling'
import { useQuery } from '@tanstack/react-query'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { QueryState } from '../../components/QueryState'
import { DeployStatusLabel } from '../../components/Status'
import { get } from '../../services/api'
import { shortSha } from '../../services/format'
import type { ActivityItem, DeployStatus } from '../../types/api'

type Row = ActivityItem & Record<string, unknown>
const FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'deploy', label: 'Deploys' },
  { value: 'service', label: 'Service' },
  { value: 'env', label: 'Environment' },
  { value: 'domain', label: 'Domains' },
] as const

/** Chronological service history from stored deploy events and audit records. */
export function EventsTab({ serviceId, onLogs }: { serviceId: string; onLogs: (deploymentId: string) => void }) {
  const [filter, setFilter] = useState<string>('all')
  const activity = useQuery({ queryKey: ['activity', serviceId], refetchInterval: poll(10_000),
    queryFn: () => get<ActivityItem[]>(`/api/services/${serviceId}/activity?limit=200`) })
  const rows = useMemo(
    () => (activity.data ?? []).filter((i) => filter === 'all' || i.kind === filter || (filter === 'deploy' && i.kind === 'deployment')),
    [activity.data, filter])
  return (
    <VStack gap={4}>
      <HStack gap={3} hAlign="between" vAlign="center" wrap="wrap">
        <SegmentedControl label="Filter events" value={filter} onChange={(v) => setFilter(v)} size="sm">
          {FILTERS.map((f) => <SegmentedControlItem key={f.value} value={f.value} label={f.label} />)}
        </SegmentedControl>
        <Text type="supporting">{rows.length} events · refreshes every 10 seconds</Text>
      </HStack>
      <QueryState query={activity}>
        {() => rows.length === 0 ? (
          <EmptyState isCompact title="No events" description={filter === 'all'
            ? 'Deploys, setting changes, environment updates and domain changes appear here.'
            : 'Nothing of this type has happened yet.'} />
        ) : (
          <Table<Row> idKey="id" density="compact" data={rows as Row[]} columns={[
            { key: 'created_at', header: 'Time', width: { type: 'pixel', value: 190 },
              renderCell: (i) => <Timestamp value={i.created_at} format="date_time" /> },
            { key: 'title', header: 'Event', renderCell: (i) => (
              <VStack gap={0.5}>
                <HStack gap={2} vAlign="center" wrap="wrap">
                  {i.status ? <DeployStatusLabel status={i.status as DeployStatus} /> : null}
                  <Text weight="semibold">{i.title}</Text>
                </HStack>
                {i.detail ? <Text type="code" color="secondary">{i.detail}</Text> : null}
              </VStack>) },
            { key: 'commit_sha', header: 'Deploy', width: { type: 'pixel', value: 170 }, renderCell: (i) => (
              i.deployment_id ? (
                <Link onClick={() => onLogs(i.deployment_id as string)}>
                  {i.commit_sha ? shortSha(i.commit_sha) : i.deployment_id.slice(0, 8)} · logs
                </Link>
              ) : <Text color="secondary">—</Text>) },
            { key: 'actor', header: 'By', width: { type: 'pixel', value: 200 }, renderCell: (i) => (
              <Text color="secondary">{i.actor ?? (i.kind === 'deploy' ? 'Rover' : '—')}</Text>) },
          ]} />
        )}
      </QueryState>
    </VStack>
  )
}
