import { useQuery } from '@tanstack/react-query'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { Step, Stepper } from '@astryxdesign/core/Stepper'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { DeployStatusLabel, IN_PROGRESS } from '../../components/Status'
import { get } from '../../services/api'
import type { Deployment, DeploymentEvent, Service } from '../../types/api'
import { LogViewer } from '../logs/LogViewer'

const ORDER = ['queued', 'preparing', 'building', 'deploying', 'live'] as const

/** Progress of one real deployment, driven only by statuses the worker persisted. */
export function DeploymentProgress({ deploymentId, service }: { deploymentId: string; service: Service }) {
  const dep = useQuery({
    queryKey: ['deploy', deploymentId],
    queryFn: () => get<Deployment & { events: DeploymentEvent[] }>(`/api/deploys/${deploymentId}`),
    refetchInterval: (q) => (q.state.data && !IN_PROGRESS.includes(q.state.data.status) ? false : 2000),
  })
  const d = dep.data
  const reached = new Set(d?.events.map((e) => e.to_status) ?? [])
  const activeIndex = d ? Math.max(0, ORDER.findIndex((s) => s === d.status)) : 0
  const ended = d && !IN_PROGRESS.includes(d.status)
  return (
    <VStack gap={4}>
      <HStack gap={3} vAlign="center">
        {d ? <DeployStatusLabel status={d.status} /> : <Text color="secondary">Loading deployment…</Text>}
        <Text type="code" color="secondary">{deploymentId.slice(0, 8)}</Text>
      </HStack>
      <Stepper activeStep={d?.status === 'live' ? ORDER.length - 1 : activeIndex} label="Deployment progress">
        {ORDER.map((s, i) => (
          <Step key={s} step={i} label={s[0].toUpperCase() + s.slice(1)}
            status={d?.status === 'failed' && i === activeIndex ? 'error' : reached.has(s) && (i < activeIndex || d?.status === 'live') ? 'success' : undefined} />
        ))}
      </Stepper>
      {d?.status === 'live' ? (
        <Banner status="success" title="Your service is live"
          description={<Link href={service.url} isExternalLink>{service.url}</Link>}
          endContent={<Button label="Open service" variant="primary" size="sm" href={`/dashboard/services/${service.id}`} />} />
      ) : null}
      {d?.status === 'failed' ? (
        <Banner status="error" title="Deployment failed" description={d.error_message ?? 'See the logs below.'}
          endContent={<Button label="Go to service" size="sm" href={`/dashboard/services/${service.id}?tab=settings`} />} />
      ) : null}
      {d && (d.status === 'cancelled' || d.status === 'superseded') ? (
        <Banner status="info" title={`Deployment ${d.status}`} />
      ) : null}
      {!ended ? <Text type="supporting">This page updates as the build worker reports progress.</Text> : null}
      <LogViewer serviceId={service.id} initialDeploymentId={deploymentId} />
    </VStack>
  )
}
