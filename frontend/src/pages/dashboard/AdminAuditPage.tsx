import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { HStack } from '@astryxdesign/core/HStack'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { detailText, type AuditEntry } from '../../features/admin'
import { usePageMeta } from '../../lib/usePageMeta'
import { get } from '../../services/api'

type Row = AuditEntry & Record<string, unknown>

function useDebounced(value: string, ms = 350): string {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

export function AdminAuditPage() {
  usePageMeta('Audit log · Admin')
  const { me } = useSession()
  const [action, setAction] = useState('')
  const [user, setUser] = useState('')
  const a = useDebounced(action.trim())
  const u = useDebounced(user.trim())
  const params = new URLSearchParams({ limit: '200', ...(a ? { action: a } : {}), ...(u ? { user: u } : {}) })
  const log = useQuery({ queryKey: ['admin-audit', a, u], queryFn: () => get<{ entries: AuditEntry[] }>(`/api/admin/audit?${params}`),
    enabled: !!me?.user.is_admin })
  if (me && !me.user.is_admin) return <Navigate to="/dashboard/settings" replace />
  return (
    <VStack gap={6}>
      <PageHeader title="Audit log"
        description="Everything recorded on this installation, newest first: sign-ins, sign-ups, deploys, deletions and admin actions." />
      <HStack gap={3} wrap="wrap">
        <TextInput label="Action" placeholder="e.g. login, deleted, admin." value={action} onChange={setAction} width={260} />
        <TextInput label="User email" placeholder="Part of an email" value={user} onChange={setUser} width={260} />
      </HStack>
      <QueryState query={log}>
        {(data) => data.entries.length === 0 ? <Text color="secondary">Nothing matches.</Text> : (
          <Table<Row> idKey="id" density="compact" data={data.entries as Row[]} columns={[
            { key: 'created_at', header: 'When', width: { type: 'pixel', value: 130 }, renderCell: (e) => <Timestamp value={e.created_at} format="relative" /> },
            { key: 'action', header: 'Action', renderCell: (e) => <Text type="code">{e.action}</Text> },
            { key: 'actor_email', header: 'By', renderCell: (e) => <Text>{e.actor_email ?? 'System'}</Text> },
            { key: 'workspace', header: 'Workspace', renderCell: (e) => <Text>{e.workspace ?? '—'}</Text> },
            { key: 'details', header: 'Details', renderCell: (e) => (
              <Text type="supporting">{[e.target_type, detailText(e.details)].filter(Boolean).join(' · ') || '—'}</Text>) },
          ]} />
        )}
      </QueryState>
      <Text type="supporting">Shows the latest 200 matching entries. IP addresses are recorded but not shown here.</Text>
    </VStack>
  )
}
