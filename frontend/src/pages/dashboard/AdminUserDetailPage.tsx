import { useState } from 'react'
import { Navigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { Selector } from '@astryxdesign/core/Selector'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { DeployStatusLabel, ServiceStatusLabel } from '../../components/Status'
import { UsageGrid } from '../../features/UsageMeters'
import { SIGN_IN_LABEL, detailText, errorMessage, type AdminUserDetail } from '../../features/admin'
import { usePageMeta } from '../../lib/usePageMeta'
import { get, post, put } from '../../services/api'
import { UserStatus } from './AdminUsersPage'

type ServiceRow = AdminUserDetail['services_list'][number] & Record<string, unknown>
type DeployRow = AdminUserDetail['deployments_list'][number] & Record<string, unknown>
type ActivityRow = AdminUserDetail['activity'][number] & Record<string, unknown>

interface ActionResult { warnings?: string[]; projects_suspended?: number; projects_resumed?: number; sessions_ended?: number }

function Actions({ u }: { u: AdminUserDetail }) {
  const qc = useQueryClient()
  const { me } = useSession()
  const [confirmSuspend, setConfirmSuspend] = useState(false)
  const [reason, setReason] = useState('')
  const [plan, setPlan] = useState<string | undefined>(undefined)
  const [note, setNote] = useState<{ status: 'success' | 'warning'; title: string; text?: string } | null>(null)
  const done = (title: string) => (r: ActionResult) => {
    setNote(r.warnings?.length ? { status: 'warning', title, text: r.warnings.join(' · ') } : { status: 'success', title })
    void qc.invalidateQueries({ queryKey: ['admin-user', u.id] })
    void qc.invalidateQueries({ queryKey: ['admin-users'] })
  }
  const suspend = useMutation({ mutationFn: () => post<ActionResult>(`/api/admin/users/${u.id}/suspend`, { reason }),
    onSuccess: (r) => { setConfirmSuspend(false); setReason(''); done(`Suspended. ${r.projects_suspended ?? 0} project(s) stopped.`)(r) } })
  const unsuspend = useMutation({ mutationFn: () => post<ActionResult>(`/api/admin/users/${u.id}/unsuspend`),
    onSuccess: (r) => done(`Suspension lifted. ${r.projects_resumed ?? 0} project(s) resumed.`)(r) })
  const signOut = useMutation({ mutationFn: () => post<ActionResult>(`/api/admin/users/${u.id}/sign-out`),
    onSuccess: (r) => done(`Signed out of ${r.sessions_ended ?? 0} session(s).`)(r) })
  const resend = useMutation({ mutationFn: () => post<ActionResult>(`/api/admin/users/${u.id}/resend-verification`),
    onSuccess: done('Verification email sent.') })
  const changePlan = useMutation({ mutationFn: (slug: string) => put<ActionResult>(`/api/admin/users/${u.id}/plan`, { plan_slug: slug }),
    onSuccess: done('Plan changed. New instance sizes apply on each service’s next deploy.') })
  const failed = [suspend, unsuspend, signOut, resend, changePlan].find((m) => m.error)
  const self = me?.user.id === u.id
  const currentSlug = u.plans.find((p) => p.name === u.plan)?.slug
  return (
    <Card>
      <VStack gap={4}>
        <Heading level={3}>Actions</Heading>
        {note ? <Banner status={note.status} title={note.title} description={note.text} /> : null}
        {failed ? <Banner status="error" title={errorMessage(failed.error, 'That did not work')} /> : null}
        <HStack gap={2} wrap="wrap" vAlign="end">
          <Selector label="Plan" size="sm" width={180} value={plan ?? currentSlug}
            onChange={(v) => setPlan(v ?? undefined)} options={u.plans.map((p) => ({ value: p.slug, label: p.name }))} />
          <Button label="Change plan" size="sm" isDisabled={!plan || plan === currentSlug} isLoading={changePlan.isPending}
            onClick={() => plan && changePlan.mutate(plan)} />
        </HStack>
        <HStack gap={2} wrap="wrap">
          <Button label="Sign out everywhere" size="sm" isDisabled={!u.active_sessions || self}
            isLoading={signOut.isPending} onClick={() => signOut.mutate()} />
          {!u.email_verified ? (
            <Button label="Resend verification email" size="sm" isLoading={resend.isPending} onClick={() => resend.mutate()} />
          ) : null}
          {u.suspended ? (
            <Button label="Lift suspension" size="sm" variant="primary" isLoading={unsuspend.isPending}
              onClick={() => unsuspend.mutate()} />
          ) : (
            <Button label="Suspend account" size="sm" variant="destructive" isDisabled={self || u.is_admin}
              onClick={() => setConfirmSuspend(true)} />
          )}
        </HStack>
        {u.is_admin && !u.suspended ? <Text type="supporting">Admins cannot be suspended.</Text> : null}
      </VStack>
      {confirmSuspend ? (
        <Dialog isOpen onOpenChange={(o) => !o && setConfirmSuspend(false)} purpose="form" width={480}>
          <DialogHeader title={`Suspend ${u.email}?`} onOpenChange={(o) => !o && setConfirmSuspend(false)} />
          <VStack gap={4} padding={4}>
            <Text>
              They are signed out everywhere and cannot sign in. Every project in workspaces they own is suspended,
              so their apps stop and deploys pause. Nothing is deleted; lifting the suspension resumes those projects.
            </Text>
            <TextInput label="Reason (kept in the audit log)" value={reason} onChange={setReason}
              placeholder="e.g. crypto mining, spam, abuse report" />
            {suspend.error ? <Banner status="error" title={errorMessage(suspend.error, 'Could not suspend')} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="Cancel" onClick={() => setConfirmSuspend(false)} />
              <Button label="Suspend account" variant="destructive" isDisabled={reason.trim().length < 3}
                isLoading={suspend.isPending} onClick={() => suspend.mutate()} />
            </HStack>
          </VStack>
        </Dialog>
      ) : null}
    </Card>
  )
}

export function AdminUserDetailPage() {
  const { userId = '' } = useParams()
  const { me } = useSession()
  const detail = useQuery({ queryKey: ['admin-user', userId], queryFn: () => get<AdminUserDetail>(`/api/admin/users/${userId}`),
    enabled: !!me?.user.is_admin && !!userId })
  usePageMeta(detail.data ? `${detail.data.email} · Users` : 'User · Admin')
  if (me && !me.user.is_admin) return <Navigate to="/dashboard/settings" replace />
  return (
    <VStack gap={6}>
      <PageHeader title={detail.data?.name || detail.data?.email || 'User'}
        description={detail.data?.name ? detail.data.email : undefined}
        breadcrumbs={[{ label: 'Users', href: '/dashboard/admin/users' }, { label: detail.data?.email ?? 'User' }]} />
      <QueryState query={detail} rows={4}>
        {(u) => (
          <VStack gap={6}>
            {u.suspended ? (
              <Banner status="error" title="This account is suspended"
                description={`${u.suspended_reason ?? 'No reason recorded'}${u.suspended_at ? ` · since ${new Date(u.suspended_at).toLocaleString()}` : ''}`} />
            ) : null}
            <Card>
              <MetadataList>
                <MetadataListItem label="Status"><UserStatus u={u} /></MetadataListItem>
                <MetadataListItem label="Signed up"><Timestamp value={u.created_at} format="relative" /></MetadataListItem>
                <MetadataListItem label="Signs in with">
                  <Text>{u.sign_in_methods.map((m) => SIGN_IN_LABEL[m] ?? m).join(', ') || '—'}</Text>
                </MetadataListItem>
                <MetadataListItem label="Last sign-in">
                  {u.last_sign_in_at ? <Timestamp value={u.last_sign_in_at} format="relative" /> : <Text>Never</Text>}
                </MetadataListItem>
                <MetadataListItem label="Active sessions"><Text hasTabularNumbers>{u.active_sessions}</Text></MetadataListItem>
                <MetadataListItem label="Plan"><Text>{u.plan ?? '—'}</Text></MetadataListItem>
                <MetadataListItem label="Workspaces">
                  <Text>{u.workspaces_list.map((w) => `${w.name} (${w.role}${w.plan ? `, ${w.plan}` : ''})`).join(' · ') || '—'}</Text>
                </MetadataListItem>
                <MetadataListItem label="GitHub App"><Text>{u.github_connected ? 'Connected' : 'Not connected'}</Text></MetadataListItem>
                <MetadataListItem label="CPU (1 h peak)">
                  <Text>{u.cpu_peak_percent == null ? '—' : `${u.cpu_peak_percent}% of one core`}</Text>
                </MetadataListItem>
              </MetadataList>
            </Card>
            <Actions u={u} />
            <VStack gap={3}>
              <Heading level={2}>Usage this period</Heading>
              {u.usage_lines.length ? <UsageGrid lines={u.usage_lines} keys={['instance_hours', 'build_minutes', 'bandwidth_gb', 'services', 'custom_domains']} />
                : <Text color="secondary">No workspace, so no usage.</Text>}
            </VStack>
            <VStack gap={3}>
              <Heading level={2}>Services ({u.services_list.length})</Heading>
              {u.services_list.length === 0 ? <Text color="secondary">No services.</Text> : (
                <Table<ServiceRow> idKey="id" density="compact" data={u.services_list as ServiceRow[]} columns={[
                  { key: 'name', header: 'Service', renderCell: (s) => (
                    <VStack gap={0.5}><Text weight="semibold">{s.name}</Text>
                      {s.project ? <Text type="supporting">{s.project}</Text> : null}</VStack>) },
                  { key: 'status', header: 'Status', renderCell: (s) => <ServiceStatusLabel status={s.status} /> },
                  { key: 'url', header: 'URL', renderCell: (s) => s.url ? <Link href={s.url} isExternalLink>{s.url.replace(/^https?:\/\//, '')}</Link> : <Text>—</Text> },
                  { key: 'repository', header: 'Repository', renderCell: (s) => <Text type="code">{s.repository ?? '—'}</Text> },
                  { key: 'region', header: 'Region', renderCell: (s) => <Text>{s.region}</Text> },
                  { key: 'created_at', header: 'Created', renderCell: (s) => <Timestamp value={s.created_at} format="relative" /> },
                ]} />
              )}
            </VStack>
            <VStack gap={3}>
              <Heading level={2}>Recent deployments</Heading>
              {u.deployments_list.length === 0 ? <Text color="secondary">No deployments.</Text> : (
                <Table<DeployRow> idKey="id" density="compact" data={u.deployments_list as DeployRow[]} columns={[
                  { key: 'service_name', header: 'Service', renderCell: (d) => (
                    <VStack gap={0.5}><Text weight="semibold">{d.service_name ?? '—'}</Text>
                      <Text type="supporting">{d.trigger}{d.commit_sha ? ` · ${d.commit_sha.slice(0, 7)}` : ''}</Text></VStack>) },
                  { key: 'status', header: 'Status', renderCell: (d) => <DeployStatusLabel status={d.status} /> },
                  { key: 'error_message', header: 'Why it failed', renderCell: (d) => d.error_message
                    ? <Text type="supporting">{d.failure_stage ? `${d.failure_stage}: ` : ''}{d.error_message}</Text>
                    : <Text color="secondary">—</Text> },
                  { key: 'created_at', header: 'When', renderCell: (d) => <Timestamp value={d.created_at} format="relative" /> },
                ]} />
              )}
            </VStack>
            <VStack gap={3}>
              <Heading level={2}>Account activity</Heading>
              {u.activity.length === 0 ? <Text color="secondary">Nothing recorded.</Text> : (
                <Table<ActivityRow> idKey="id" density="compact" data={u.activity as ActivityRow[]} columns={[
                  { key: 'action', header: 'Action', renderCell: (a) => (
                    <VStack gap={0.5}><Text type="code">{a.action}</Text>
                      {a.by_admin ? <Text type="supporting">by an admin</Text> : null}</VStack>) },
                  { key: 'details', header: 'Details', renderCell: (a) => <Text type="supporting">{detailText(a.details) || '—'}</Text> },
                  { key: 'created_at', header: 'When', renderCell: (a) => <Timestamp value={a.created_at} format="relative" /> },
                ]} />
              )}
            </VStack>
          </VStack>
        )}
      </QueryState>
    </VStack>
  )
}
