import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { poll } from '../../services/polling'
import { AlertTriangle, Plus, Rocket, Server } from 'lucide-react'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { Text } from '@astryxdesign/core/Text'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useOrgId } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { ServiceStatusLabel } from '../../components/Status'
import { UsageGrid } from '../../features/UsageMeters'
import { DeploymentsTable } from '../../features/service/DeploymentsTable'
import { get } from '../../services/api'
import { actionLabel } from '../../services/format'
import type { Overview } from '../../types/api'
import { usePageMeta } from '../../lib/usePageMeta'

function Stat({ label, value, hint, icon }: {
  label: string; value: number | string; hint?: string; icon: typeof Server
}) {
  return (
    <Card className="rover-stat-card" padding={5}>
      <VStack gap={2}>
        <HStack hAlign="between" vAlign="center">
          <Text type="supporting" weight="medium">{label}</Text>
          <Icon icon={icon} size="sm" color="secondary" />
        </HStack>
        <Text size="3xl" weight="semibold" hasTabularNumbers>{value}</Text>
        {hint ? <Text type="supporting">{hint}</Text> : null}
      </VStack>
    </Card>
  )
}

export function OverviewPage() {
  usePageMeta('Overview')
  const orgId = useOrgId()
  const overview = useQuery({ queryKey: ['overview', orgId], queryFn: () => get<Overview>(`/api/orgs/${orgId}/overview`),
    refetchInterval: poll(15_000) })
  // "Clear all" only hides activity in this browser: the audit log behind it is a security record and stays.
  const clearedKey = `rover.activityClearedAt.${orgId}`
  const [, rerender] = useState(0)
  const clearedAt = Date.parse(localStorage.getItem(clearedKey) ?? '') || 0
  const shown = <T extends { created_at: string }>(items: T[]) =>
    items.filter((a) => Date.parse(a.created_at) > clearedAt)
  const clearActivity = (latest?: string) => {
    if (!latest) return
    localStorage.setItem(clearedKey, latest)
    rerender((n) => n + 1)
  }
  return (
    <VStack gap={6}>
      <PageHeader
        title="Overview"
        description="Services, recent deployments, and usage for this workspace."
        actions={<Button label="New service" variant="primary" icon={<Icon icon={Plus} />} href="/dashboard/services/new" />}
      />
      <QueryState query={overview} rows={4}>
        {(o) => (
          <VStack gap={6}>
            <Grid columns={{ minWidth: 200 }} gap={4}>
              <Stat label="Active services" value={o.services.live} hint={`${o.services.total} total`} icon={Server} />
              <Stat label="Total deployments" value={o.deployments.total} hint="All time" icon={Rocket} />
              <Stat label="Failed deployments" value={o.deployments.failed_this_period} hint="This billing period" icon={AlertTriangle} />
            </Grid>
            <VStack gap={3}>
              <Heading level={2}>Usage this period</Heading>
              <Text type="supporting">
                <Timestamp value={o.period.start} format="date" /> â€“ <Timestamp value={o.period.end} format="date" />
              </Text>
              <UsageGrid lines={o.usage} keys={['instance_hours', 'bandwidth_gb', 'build_minutes']} />
            </VStack>
            <Grid columns={{ minWidth: 340 }} gap={4}>
              <Card>
                <VStack gap={3}>
                  <Heading level={3}>Service health</Heading>
                  {o.service_health.length === 0 ? (
                    <EmptyState isCompact title="No services yet" description="Create a service to deploy your first app."
                      actions={<Button label="New service" size="sm" href="/dashboard/services/new" />} />
                  ) : (
                    <List hasDividers density="compact">
                      {o.service_health.map((s) => (
                        <ListItem key={s.id} label={s.name} href={`/dashboard/services/${s.id}`}
                          endContent={<ServiceStatusLabel status={s.status} />} />
                      ))}
                    </List>
                  )}
                </VStack>
              </Card>
              <Card>
                <VStack gap={3}>
                  <HStack hAlign="between" vAlign="center">
                    <Heading level={3}>Recent activity</Heading>
                    {shown(o.recent_activity).length ? (
                      <Button label="Clear all" variant="ghost" size="sm"
                        onClick={() => clearActivity(o.recent_activity[0]?.created_at)} />
                    ) : null}
                  </HStack>
                  {shown(o.recent_activity).length === 0 ? <Text color="secondary">No new activity.</Text> : (
                    <List density="compact">
                      {shown(o.recent_activity).map((a) => (
                        <ListItem key={a.id} label={actionLabel(a.action)}
                          endContent={<Timestamp value={a.created_at} format="relative_short" />} />
                      ))}
                    </List>
                  )}
                </VStack>
              </Card>
            </Grid>
            <VStack gap={3}>
              <HStack hAlign="between" vAlign="center">
                <Heading level={2}>Recent deployments</Heading>
                <Link href="/dashboard/deployments">All deployments</Link>
              </HStack>
              <DeploymentsTable deployments={o.recent_deployments} showService />
            </VStack>
          </VStack>
        )}
      </QueryState>
    </VStack>
  )
}
