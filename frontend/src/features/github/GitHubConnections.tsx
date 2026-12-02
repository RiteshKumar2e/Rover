import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Unlink } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { QueryState } from '../../components/QueryState'
import { StatusLabel } from '../../components/Status'
import { ApiError, del, get } from '../../services/api'
import type { GitHubInstallation, GitHubStatus } from '../../types/api'

const RETURN_MESSAGES: Record<string, { status: 'success' | 'info'; title: string; description: string }> = {
  connected: { status: 'success', title: 'GitHub connected',
    description: 'The repositories you granted are now available when you create a service.' },
  updated: { status: 'success', title: 'GitHub access updated',
    description: 'Repository access changes from GitHub are applied. Newly granted repositories appear right away.' },
  requested: { status: 'info', title: 'Installation requested',
    description: 'A GitHub organization owner has to approve the Rover app. Connect again once they have.' },
}

export function selectionLabel(i: GitHubInstallation): string {
  return i.repository_selection === 'all' ? 'All repositories' : i.repository_selection === 'selected' ? 'Selected repositories' : '—'
}

/** GitHub accounts and organizations connected to this Rover organization. */
export function GitHubConnections({ orgId }: { orgId: string }) {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const returned = RETURN_MESSAGES[params.get('github') ?? '']
  const [unlink, setUnlink] = useState<GitHubInstallation | null>(null)
  const status = useQuery({ queryKey: ['github-status', orgId], queryFn: () => get<GitHubStatus>(`/api/github/status?org_id=${orgId}`) })
  const installs = useQuery({ queryKey: ['installations', orgId], enabled: !!status.data?.configured,
    queryFn: () => get<GitHubInstallation[]>(`/api/orgs/${orgId}/github/installations`) })
  const disconnect = useMutation({
    mutationFn: (id: string) => del(`/api/github/installations/${id}`),
    onSuccess: () => {
      setUnlink(null)
      qc.invalidateQueries({ queryKey: ['installations', orgId] })
      qc.invalidateQueries({ queryKey: ['repos'] })
    },
  })
  const dismiss = () => { params.delete('github'); setParams(params, { replace: true }) }

  return (
    <>
    <QueryState query={status}>
      {(s) => !s.configured ? (
        <VStack gap={3}>
          <Banner status="warning" title="The GitHub App is not configured on this installation"
            description="Deploys from public Git URLs still work. An administrator must register a GitHub App and set the missing variables." />
          <MetadataList label={{ position: 'start', width: 160 }}>
            <MetadataListItem label="Missing variables"><Text type="code">{s.missing.join(', ')}</Text></MetadataListItem>
            <MetadataListItem label="Webhook URL"><Text type="code">{s.webhook_url}</Text></MetadataListItem>
            <MetadataListItem label="Setup URL"><Text type="code">{s.setup_url}</Text></MetadataListItem>
          </MetadataList>
        </VStack>
      ) : (
        <VStack gap={3}>
          {returned ? <Banner status={returned.status} title={returned.title} description={returned.description} onDismiss={dismiss} /> : null}
          {installs.isLoading ? <Text color="secondary">Loading connected accounts…</Text>
            : installs.error ? <Banner status="error" title="Could not load GitHub connections"
                description={installs.error instanceof ApiError ? installs.error.message : undefined} />
            : installs.data?.length ? (
              <Table<GitHubInstallation & Record<string, unknown>> idKey="id" density="compact"
                data={installs.data as (GitHubInstallation & Record<string, unknown>)[]} columns={[
                  { key: 'account_login', header: 'Account', renderCell: (i) => <Text weight="semibold">{i.account_login}</Text> },
                  { key: 'account_type', header: 'Type', renderCell: (i) => <Text>{i.account_type === 'Organization' ? 'Organization' : 'Personal'}</Text> },
                  { key: 'repository_selection', header: 'Repository access', renderCell: (i) => <Text>{selectionLabel(i)}</Text> },
                  { key: 'suspended', header: 'Status', renderCell: (i) => (
                    <StatusLabel variant={i.suspended ? 'warning' : 'success'} label={i.suspended ? 'Suspended on GitHub' : 'Connected'} />) },
                  { key: 'id', header: '', renderCell: (i) => (
                    <HStack gap={1} hAlign="end">
                      {i.manage_url ? <Button label="Configure" size="sm" variant="ghost" href={i.manage_url} target="_blank"
                        icon={<Icon icon={ExternalLink} />} /> : null}
                      <Button label="Disconnect" size="sm" variant="ghost" icon={<Icon icon={Unlink} />} onClick={() => setUnlink(i)} />
                    </HStack>) },
                ]} />
            ) : (
              <Text color="secondary">
                No GitHub account connected yet. Connect your personal account or a GitHub organization, then choose
                all repositories or only the ones Rover may build.
              </Text>
            )}
          {s.install_url ? (
            <HStack gap={2}>
              <Button label={installs.data?.length ? 'Connect another account' : 'Connect GitHub'} variant="primary" href={s.install_url} />
            </HStack>
          ) : null}
          <Text type="supporting">
            To add or remove repositories, use Configure: changes on GitHub apply in Rover immediately.
            Rover only ever sees repositories you grant, and only members of this organization can use them.
          </Text>
        </VStack>
      )}
    </QueryState>
      {unlink ? (
        <Dialog isOpen onOpenChange={(o) => !o && setUnlink(null)} purpose="form" width={480}>
          <DialogHeader title={`Disconnect ${unlink.account_login}?`} onOpenChange={(o) => !o && setUnlink(null)} />
          <VStack gap={4} padding={4}>
            <Text>
              Services built from {unlink.account_login}'s repositories keep running and keep their history, but new
              deploys are paused until you connect the account again. The Rover app stays installed on GitHub; uninstall
              it there to revoke access completely.
            </Text>
            {disconnect.error ? <Banner status="error" title={disconnect.error instanceof ApiError ? disconnect.error.message : 'Could not disconnect'} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="Cancel" onClick={() => setUnlink(null)} />
              <Button label="Disconnect" variant="destructive" isLoading={disconnect.isPending}
                onClick={() => disconnect.mutate(unlink.id)} />
            </HStack>
          </VStack>
        </Dialog>
      ) : null}
    </>
  )
}
