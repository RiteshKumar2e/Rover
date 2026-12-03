import { useState } from 'react'
import { poll } from '../../services/polling'
import { Navigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { HStack } from '@astryxdesign/core/HStack'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { Switch } from '@astryxdesign/core/Switch'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { regionLabel, type RegionCatalog, type RegionInfo } from '../../features/regions'
import { usePageMeta } from '../../hooks/usePageMeta'
import { ApiError, get, patch } from '../../services/api'

type Row = RegionInfo & Record<string, unknown>

function ProviderIdCell({ r, save }: { r: RegionInfo; save: (v: Partial<RegionInfo>) => void }) {
  const [v, setV] = useState(r.provider_region_id)
  return (
    <HStack gap={1} vAlign="center">
      <TextInput label={`Provider region ID for ${r.name}`} isLabelHidden size="sm" width={150} value={v} onChange={setV} />
      {v !== r.provider_region_id ? <Button label="Save" size="sm" onClick={() => save({ provider_region_id: v })} /> : null}
    </HStack>
  )
}

export function AdminRegionsPage() {
  usePageMeta('Regions · Admin')
  const { me } = useSession()
  const qc = useQueryClient()
  const regions = useQuery({ queryKey: ['admin-regions'], queryFn: () => get<RegionCatalog>('/api/admin/regions'),
    refetchInterval: poll(15_000), enabled: !!me?.user.is_admin })
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<RegionInfo> }) => patch(`/api/admin/regions/${id}`, body),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['admin-regions'] })
      void qc.invalidateQueries({ queryKey: ['regions'] })
    },
  })
  if (me && !me.user.is_admin) return <Navigate to="/dashboard/settings" replace />
  return (
    <VStack gap={6}>
      <PageHeader title="Regions" description="Where services can be deployed. A region is deployable only while a Rover worker started with ROVER_REGION=<id> is online there." />
      {update.error ? <Banner status="error" title={update.error instanceof ApiError ? update.error.message : 'Update failed'} /> : null}
      <QueryState query={regions}>
        {(data) => (
          <Table<Row> idKey="id" data={data.regions as Row[]} density="compact" columns={[
            { key: 'name', header: 'Region', renderCell: (r) => (
              <VStack gap={0.5}><Text weight="semibold">{regionLabel(r)}</Text><Text type="code" color="secondary">{r.id} · {r.group}</Text></VStack>) },
            { key: 'status', header: 'Provisioning', renderCell: (r) => (
              <VStack gap={0.5}>
                <HStack gap={1} vAlign="center">
                  <StatusDot variant={r.worker_online ? 'success' : 'neutral'} label={r.worker_online ? 'Worker online' : 'No worker'} />
                  <Text>{r.worker_online ? 'Verified · worker online' : 'Unverified · no worker'}</Text>
                </HStack>
                {r.last_error ? <Text type="supporting">{r.last_error}</Text> : null}
              </VStack>) },
            { key: 'provider', header: 'Provider', renderCell: (r) => <Text>{r.provider}</Text> },
            { key: 'provider_region_id', header: 'Provider region ID', renderCell: (r) => (
              <ProviderIdCell r={r} save={(body) => update.mutate({ id: r.id, body })} />) },
            { key: 'enabled', header: 'Enabled', renderCell: (r) => (
              <Switch label={`Enable ${r.name}`} isLabelHidden value={r.enabled}
                onChange={(v) => update.mutate({ id: r.id, body: { enabled: v } })} />) },
            { key: 'flags', header: 'Defaults', renderCell: (r) => (
              <HStack gap={1} wrap="wrap">
                <Button label={r.recommended ? 'Recommended' : 'Recommend'} size="sm" variant={r.recommended ? 'secondary' : 'ghost'}
                  isDisabled={r.recommended} onClick={() => update.mutate({ id: r.id, body: { recommended: true } })} />
                <Button label={r.is_default ? 'Default' : 'Make default'} size="sm" variant={r.is_default ? 'secondary' : 'ghost'}
                  isDisabled={r.is_default} onClick={() => update.mutate({ id: r.id, body: { is_default: true } })} />
              </HStack>) },
          ]} />
        )}
      </QueryState>
      <Text type="supporting">
        Enabling a region only lists it. Users can deploy there once a worker host for it is running and sending heartbeats.
      </Text>
    </VStack>
  )
}
