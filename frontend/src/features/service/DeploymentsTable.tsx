import { MoreHorizontal } from 'lucide-react'
import { DropdownMenu, DropdownMenuItem } from '@astryxdesign/core/DropdownMenu'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Link } from '@astryxdesign/core/Link'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { DeployStatusLabel, IN_PROGRESS } from '../../components/Status'
import { TRIGGER_LABEL, duration, shortSha } from '../../services/format'
import type { Deployment } from '../../types/api'
import { FAILURE_STAGE_LABEL } from './failure'
import { useServiceAction } from './hooks'

type Row = Deployment & Record<string, unknown>

function Actions({ d, currentId, onLogs }: { d: Deployment; currentId: string | null; onLogs?: (id: string) => void }) {
  const action = useServiceAction(d.service_id)
  const canRollback = (d.status === 'live' || d.status === 'superseded') && !!d.image_ref && d.id !== currentId
  return (
    <DropdownMenu
      alignment="end"
      renderTrigger={(props) => (
        <IconButton {...props} label={`Actions for deployment ${d.id.slice(0, 8)}`} variant="ghost" size="sm"
          icon={<Icon icon={MoreHorizontal} />} />
      )}
    >
      {onLogs ? <DropdownMenuItem label="View logs" onClick={() => onLogs(d.id)} /> : null}
      <DropdownMenuItem label="Redeploy this commit"
        onClick={() => action.mutate({ path: `/api/deploys/${d.id}/redeploy`, success: 'Redeploy queued' })} />
      {canRollback ? (
        <DropdownMenuItem label="Roll back to this version" description="Reuses the built image"
          onClick={() => action.mutate({ path: `/api/deploys/${d.id}/rollback`, success: 'Rollback queued' })} />
      ) : null}
      {IN_PROGRESS.includes(d.status) && !d.cancel_requested ? (
        <DropdownMenuItem label="Cancel deployment" variant="destructive"
          onClick={() => action.mutate({ path: `/api/deploys/${d.id}/cancel`, success: 'Cancellation requested' })} />
      ) : null}
    </DropdownMenu>
  )
}

export function DeploymentsTable({ deployments, currentId = null, showService = false, onLogs }: {
  deployments: Deployment[]
  currentId?: string | null
  showService?: boolean
  onLogs?: (id: string) => void
}) {
  if (deployments.length === 0) {
    return <EmptyState title="No deployments yet" description="Deployments appear here when you deploy a service." />
  }
  return (
    <Table<Row>
      idKey="id"
      data={deployments as Row[]}
      density="compact"
      hasHover
      columns={[
        { key: 'status', header: 'Status', renderCell: (d) => (
          <VStack gap={0.5}>
            <DeployStatusLabel status={d.status} />
            {d.id === currentId ? <Text type="supporting">Current</Text> : null}
            {d.cancel_requested && IN_PROGRESS.includes(d.status) ? <Text type="supporting">Cancelling…</Text> : null}
            {d.failure_stage ? <Text type="supporting">at {FAILURE_STAGE_LABEL[d.failure_stage] ?? d.failure_stage}</Text> : null}
          </VStack>
        ) },
        ...(showService ? [{ key: 'service_name', header: 'Service', renderCell: (d: Row) => (
          <Link href={`/dashboard/services/${d.service_id}`}>{d.service_name ?? d.service_id.slice(0, 8)}</Link>
        ) }] : []),
        { key: 'commit', header: 'Commit', renderCell: (d) => (
          <VStack gap={0.5}>
            <Text type="code">{shortSha(d.commit_sha)} · {d.branch}</Text>
            {d.commit_message ? <Text type="supporting" maxLines={1}>{d.commit_message}</Text> : null}
            {d.error_message && d.status === 'failed' ? (
              // Truncated here; the deployment detail banner in Logs shows it in full.
              <Text type="supporting" maxLines={2}>{d.error_message}</Text>
            ) : null}
            {d.status === 'failed' && onLogs ? <Link onClick={() => onLogs(d.id)}>View logs and details</Link> : null}
          </VStack>
        ) },
        { key: 'trigger', header: 'Trigger', renderCell: (d) => <Text>{TRIGGER_LABEL[d.trigger] ?? d.trigger}</Text> },
        { key: 'created_at', header: 'Created', renderCell: (d) => <Timestamp value={d.created_at} format="relative" /> },
        { key: 'duration', header: 'Duration', renderCell: (d) => (
          <Text hasTabularNumbers>{d.failure_stage === 'handoff' ? 'Did not start' : duration(d.started_at, d.completed_at)}</Text>
        ) },
        { key: 'actions', header: '', align: 'end', renderCell: (d) => <Actions d={d} currentId={currentId} onLogs={onLogs} /> },
      ]}
    />
  )
}
