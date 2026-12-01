import { HStack } from '@astryxdesign/core/HStack'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { Text } from '@astryxdesign/core/Text'
import type { DeployStatus, ServiceStatus } from '../types/api'

type Variant = 'success' | 'warning' | 'error' | 'accent' | 'neutral'

const DEPLOY: Record<DeployStatus, [Variant, string]> = {
  queued: ['neutral', 'Queued'],
  preparing: ['accent', 'Preparing'],
  building: ['accent', 'Building'],
  deploying: ['accent', 'Deploying'],
  live: ['success', 'Live'],
  failed: ['error', 'Failed'],
  cancelled: ['neutral', 'Cancelled'],
  superseded: ['neutral', 'Superseded'],
}

const SERVICE: Record<ServiceStatus, [Variant, string]> = {
  created: ['neutral', 'Not deployed'],
  deploying: ['accent', 'Deploying'],
  live: ['success', 'Live'],
  failed: ['error', 'Failed'],
  stopped: ['neutral', 'Stopped'],
  suspended: ['warning', 'Suspended'],
  deleted: ['neutral', 'Deleted'],
}

export const IN_PROGRESS: DeployStatus[] = ['queued', 'preparing', 'building', 'deploying']

/** Status dot with visible text. Use this, not a bare StatusDot, wherever the state must be readable. */
export function StatusLabel({ variant, label, pulsing }: { variant: Variant; label: string; pulsing?: boolean }) {
  return (
    <HStack gap={1} vAlign="center">
      <StatusDot variant={variant} label={label} isPulsing={pulsing} />
      <Text type="label" size="sm">
        {label}
      </Text>
    </HStack>
  )
}

export function DeployStatusLabel({ status }: { status: DeployStatus }) {
  const [variant, label] = DEPLOY[status] ?? ['neutral', status]
  return <StatusLabel variant={variant} label={label} pulsing={IN_PROGRESS.includes(status) && status !== 'queued'} />
}

export function ServiceStatusLabel({ status }: { status: ServiceStatus }) {
  const [variant, label] = SERVICE[status] ?? ['neutral', status]
  return <StatusLabel variant={variant} label={label} pulsing={status === 'deploying'} />
}
