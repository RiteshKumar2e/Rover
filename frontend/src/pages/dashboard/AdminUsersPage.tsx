import { useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Card } from '@astryxdesign/core/Card'
import { Grid } from '@astryxdesign/core/Grid'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { StatusLabel } from '../../components/Status'
import { usePageMeta } from '../../lib/usePageMeta'
import { get } from '../../services/api'

export interface AdminUser {
  id: string
  email: string
  name: string
  created_at: string
  email_verified: boolean
  is_admin: boolean
  deleted: boolean
  sign_in_methods: string[]
  last_sign_in_at: string | null
  active_sessions: number
  plan: string | null
  workspaces: number
  projects: number
  services: number
  live_services: number
  deployments: number
  failed_deployments: number
  last_deploy_at: string | null
  github_connected: boolean
}

export interface AdminUsers {
  summary: {
    users: number
    verified: number
    new_last_7_days: number
    active_last_7_days: number
    with_live_services: number
    github_connected: number
  }
  users: AdminUser[]
}

type Row = AdminUser & Record<string, unknown>

const METHOD_LABEL: Record<string, string> = { password: 'Email', github: 'GitHub', google: 'Google' }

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
        description="Everyone who signed up to this Rover installation, how they sign in and what they run. Passwords, tokens and environment variables are never shown." />
      <QueryState query={users} rows={4}>
        {(data) => {
          const s = data.summary
          const rows = data.users.filter((u) => !q || u.email.toLowerCase().includes(q) || u.name.toLowerCase().includes(q))
          return (
            <VStack gap={6}>
              <Grid columns={{ minWidth: 180 }} gap={4}>
                <Stat label="Users" value={s.users} hint={`${s.verified} verified email`} />
                <Stat label="New" value={s.new_last_7_days} hint="Signed up in the last 7 days" />
                <Stat label="Active" value={s.active_last_7_days} hint="Signed in in the last 7 days" />
                <Stat label="Running apps" value={s.with_live_services} hint="Users with a live service" />
                <Stat label="GitHub connected" value={s.github_connected} hint="Users with the GitHub App" />
              </Grid>
              <TextInput label="Search users" isLabelHidden placeholder="Search by email or name" value={search}
                onChange={setSearch} width={320} />
              <Table<Row> idKey="id" density="compact" data={rows as Row[]} columns={[
                { key: 'email', header: 'User', renderCell: (u) => (
                  <VStack gap={0.5}>
                    <Text weight="semibold">{u.name || u.email}</Text>
                    {u.name ? <Text type="supporting">{u.email}</Text> : null}
                    {u.is_admin ? <Text type="supporting">Admin</Text> : null}
                  </VStack>) },
                { key: 'status', header: 'Status', renderCell: (u) => u.deleted
                  ? <StatusLabel variant="neutral" label="Deleted" />
                  : <StatusLabel variant={u.email_verified ? 'success' : 'warning'} label={u.email_verified ? 'Verified' : 'Unverified'} /> },
                { key: 'created_at', header: 'Signed up', renderCell: (u) => <Timestamp value={u.created_at} format="relative" /> },
                { key: 'sign_in_methods', header: 'Signs in with', renderCell: (u) => (
                  <Text>{u.sign_in_methods.map((m) => METHOD_LABEL[m] ?? m).join(', ') || '—'}</Text>) },
                { key: 'last_sign_in_at', header: 'Last sign-in', renderCell: (u) => u.last_sign_in_at
                  ? <VStack gap={0.5}><Timestamp value={u.last_sign_in_at} format="relative" />
                      <Text type="supporting">{u.active_sessions} active session{u.active_sessions === 1 ? '' : 's'}</Text></VStack>
                  : <Text color="secondary">Never</Text> },
                { key: 'plan', header: 'Plan', renderCell: (u) => <Text>{u.plan ?? '—'}</Text> },
                { key: 'services', header: 'Apps', renderCell: (u) => (
                  <VStack gap={0.5}>
                    <Text hasTabularNumbers>{u.live_services} live of {u.services}</Text>
                    <Text type="supporting">{u.projects} project{u.projects === 1 ? '' : 's'}{u.github_connected ? ' · GitHub' : ''}</Text>
                  </VStack>) },
                { key: 'deployments', header: 'Deploys', renderCell: (u) => (
                  <VStack gap={0.5}>
                    <Text hasTabularNumbers>{u.deployments}{u.failed_deployments ? ` (${u.failed_deployments} failed)` : ''}</Text>
                    {u.last_deploy_at ? <Text type="supporting">Last <Timestamp value={u.last_deploy_at} format="relative" /></Text> : null}
                  </VStack>) },
              ]} />
              {rows.length === 0 ? <Text color="secondary">No user matches “{search}”.</Text> : null}
            </VStack>
          )
        }}
      </QueryState>
    </VStack>
  )
}
