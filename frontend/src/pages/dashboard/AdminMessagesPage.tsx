import { useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Banner } from '@astryxdesign/core/Banner'
import { Link } from '@astryxdesign/core/Link'
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl'
import { Selector } from '@astryxdesign/core/Selector'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { errorMessage, type ContactMessage } from '../../features/admin'
import { usePageMeta } from '../../lib/usePageMeta'
import { get, patch } from '../../services/api'

type Row = ContactMessage & Record<string, unknown>
type Filter = 'new' | 'read' | 'resolved' | 'all'

export function AdminMessagesPage() {
  usePageMeta('Messages · Admin')
  const { me } = useSession()
  const qc = useQueryClient()
  const [filter, setFilter] = useState<Filter>('new')
  const list = useQuery({
    queryKey: ['admin-messages', filter],
    queryFn: () => get<{ counts: Record<string, number>; messages: ContactMessage[] }>(
      `/api/admin/contact-messages${filter === 'all' ? '' : `?status=${filter}`}`),
    enabled: !!me?.user.is_admin,
  })
  const update = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => patch(`/api/admin/contact-messages/${id}`, { status }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['admin-messages'] }),
  })
  if (me && !me.user.is_admin) return <Navigate to="/dashboard/settings" replace />
  const counts = list.data?.counts
  return (
    <VStack gap={6}>
      <PageHeader title="Messages" description="What people sent through the website's contact form. Reply by email; mark a message resolved when it is handled." />
      <SegmentedControl label="Show" value={filter} onChange={(v) => setFilter(v as Filter)}>
        <SegmentedControlItem value="new" label={`New${counts ? ` (${counts.new})` : ''}`} />
        <SegmentedControlItem value="read" label={`Read${counts ? ` (${counts.read})` : ''}`} />
        <SegmentedControlItem value="resolved" label={`Resolved${counts ? ` (${counts.resolved})` : ''}`} />
        <SegmentedControlItem value="all" label="All" />
      </SegmentedControl>
      {update.error ? <Banner status="error" title={errorMessage(update.error, 'Could not update the message')} /> : null}
      <QueryState query={list}>
        {(data) => data.messages.length === 0 ? <Text color="secondary">No messages here.</Text> : (
          <Table<Row> idKey="id" density="compact" data={data.messages as Row[]} columns={[
            { key: 'name', header: 'From', width: { type: 'pixel', value: 220 }, renderCell: (m) => (
              <VStack gap={0.5}>
                <Text weight="semibold">{m.name}</Text>
                <Link href={`mailto:${m.email}?subject=${encodeURIComponent(`Re: your message to Rover (${m.topic})`)}`}>{m.email}</Link>
              </VStack>) },
            { key: 'message', header: 'Message', renderCell: (m) => (
              <VStack gap={0.5}>
                <Text type="supporting">{m.topic}</Text>
                <Text>{m.message}</Text>
              </VStack>) },
            { key: 'created_at', header: 'Received', width: { type: 'pixel', value: 130 }, renderCell: (m) => <Timestamp value={m.created_at} format="relative" /> },
            { key: 'status', header: 'Status', width: { type: 'pixel', value: 150 }, renderCell: (m) => (
              <Selector label={`Status of the message from ${m.email}`} isLabelHidden size="sm" width={130} value={m.status}
                onChange={(v) => v && v !== m.status && update.mutate({ id: m.id, status: v })}
                options={[{ value: 'new', label: 'New' }, { value: 'read', label: 'Read' }, { value: 'resolved', label: 'Resolved' }]} />) },
          ]} />
        )}
      </QueryState>
    </VStack>
  )
}
