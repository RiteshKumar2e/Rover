import { useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Card } from '@astryxdesign/core/Card'
import { Grid } from '@astryxdesign/core/Grid'
import { Link } from '@astryxdesign/core/Link'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { StatusLabel } from '../../components/Status'
import { SIGN_IN_LABEL, worstUsage, type AdminUser, type AdminUsers } from '../../features/admin'
import { usePageMeta } from '../../lib/usePageMeta'
import { get } from '../../services/api'

type Row = AdminUser & Record<string, unknown>

function Stat({ label, value, hint }: { label: string; value: number; hint: string }) {
  return (
    <Card padding={5}>
      <VStack gap={1}>
        <Text type="supporting" weight="medium">{label}</Text>
        <Text size="2xl" weight="semibold" hasTabularNumbers>{value}</Text>
        <Text type="supporting">{hint}</Text>
      </VStack>
    </Card>
  )
}

export function UserStatus({ u }: { u: AdminUser }) {
  if (u.deleted) return <StatusLabel variant="neutral" label="Deleted" />
  if (u.suspended) return <StatusLabel variant="error" label="Suspended" />
  return <StatusLabel variant={u.email_verified ? 'success' : 'warning'} label={u.email_verified ? 'Verified' : 'Unverified'} />
}

export function AdminUsersPage() {
  usePageMeta('Users · Admin')
  const { me } = useSession()
  const [search, setSearch] = useState('')
  // Not polled: every load is written to the audit log.
  const users = useQuery({ queryKey: ['admin-users'], queryFn: () => get<AdminUsers>('/api/admin/users'),
    enabled: !!me?.user.is_admin })
  if (me && !me.user.is_admin) return <Navigate to="/dashboard/settings" replace />
  const q = search.trim().toLowerCase()
  return (
    <VStack gap={6}>
      <PageHeader title="Users"
        description="Everyone who signed up to this Rover installation, how they sign in, what they run and how much they use. Passwords, tokens and environment variables are never shown." />
      <QueryState query={users} rows={4}>
        {(data) => {
          const s = data.summary
          const rows = data.users.filter((u) => !q || u.email.toLowerCase().includes(q) || u.name.toLowerCase().includes(q))
          return (
            <VStack gap={6}>
              <Grid columns={{ minWidth: 170 }} gap={4}>
                <Stat label="Users" value={s.users} hint={`${s.verified} verified email`} />
                <Stat label="New" value={s.new_last_7_days} hint="Signed up in the last 7 days" />
                <Stat label="Active" value={s.active_last_7_days} hint="Signed in in the last 7 days" />
                <Stat label="Running apps" value={s.with_live_services} hint="Users with a live service" />
                <Stat label="Near a limit" value={s.near_or_over_limit} hint="Over 80% of a monthly quota" />
                <Stat label="Suspended" value={s.suspended} hint="Cannot sign in or deploy" />
              </Grid>
              <TextInput label="Search users" isLabelHidden placeholder="Search by email or name" value={search}
                onChange={setSearch} width={320} />
              <Table<Row> idKey="id" density="compact" data={rows as Row[]} columns={[
                { key: 'email', header: 'User', renderCell: (u) => (
                  <VStack gap={0.5}>
                    <Link href={`/dashboard/admin/users/${u.id}`}>{u.name || u.email}</Link>
                    {u.name ? <Text type="supporting">{u.email}</Text> : null}
                    {u.is_admin ? <Text type="supporting">Admin</Text> : null}
                  </VStack>) },
                { key: 'status', header: 'Status', renderCell: (u) => <UserStatus u={u} /> },
                { key: 'created_at', header: 'Signed up', renderCell: (u) => <Timestamp value={u.created_at} format="relative" /> },
                { key: 'sign_in_methods', header: 'Signs in with', renderCell: (u) => (
                  <VStack gap={0.5}>
                    <Text>{u.sign_in_methods.map((m) => SIGN_IN_LABEL[m] ?? m).join(', ') || '—'}</Text>
                    {u.last_sign_in_at
                      ? <Text type="supporting">Last <Timestamp value={u.last_sign_in_at} format="relative" /></Text>
                      : <Text type="supporting">Never signed in</Text>}
                  </VStack>) },
                { key: 'services', header: 'Apps', renderCell: (u) => (
                  <VStack gap={0.5}>
                    <Text hasTabularNumbers>{u.live_services} live of {u.services}</Text>
                    <Text type="supporting">{u.deployments} deploy{u.deployments === 1 ? '' : 's'}{u.failed_deployments ? ` · ${u.failed_deployments} failed` : ''}</Text>
                  </VStack>) },
                { key: 'usage', header: 'Usage', renderCell: (u) => {
                  const worst = worstUsage(u.usage)
                  return (
                    <VStack gap={0.5}>
                      <Text>{u.plan ?? '—'}</Text>
                      {worst ? (
                        <Text type="supporting" color={worst.state === 'ok' ? 'secondary' : undefined}>
                          {worst.label} {Math.round(worst.percent ?? 0)}%{worst.state === 'exceeded' ? ' · over limit' : ''}
                        </Text>
                      ) : null}
                    </VStack>
                  )
                } },
                { key: 'cpu_peak_percent', header: 'CPU (1 h peak)', renderCell: (u) => u.cpu_peak_percent == null
                  ? <Text color="secondary">—</Text>
                  : <StatusLabel variant={u.cpu_peak_percent >= 90 ? 'error' : u.cpu_peak_percent >= 60 ? 'warning' : 'neutral'}
                      label={`${u.cpu_peak_percent}%`} /> },
              ]} />
              {rows.length === 0 ? <Text color="secondary">No user matches “{search}”.</Text> : null}
              <Text type="supporting">CPU is the busiest container in the last hour; 100% is one full core. A service pinned near its limit for hours is worth a look.</Text>
            </VStack>
          )
        }}
      </QueryState>
    </VStack>
  )
}
