import { Grid } from '@astryxdesign/core/Grid'
import { HStack } from '@astryxdesign/core/HStack'
import { ProgressBar } from '@astryxdesign/core/ProgressBar'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { Card } from '@astryxdesign/core/Card'
import { quotaValue } from '../services/format'
import type { QuotaLine } from '../types/api'

const VARIANT = { ok: 'accent', warning: 'warning', exceeded: 'error' } as const

export function UsageMeter({ line }: { line: QuotaLine }) {
  if (line.state === 'not_measured') {
    return (
      <VStack gap={1}>
        <HStack hAlign="between"><Text weight="semibold">{line.label}</Text><Text type="supporting">Limit {quotaValue(line.limit, line.unit)}</Text></HStack>
        <Text type="supporting">Not metered yet on this installation.</Text>
      </VStack>
    )
  }
  if (line.state === 'limit') {
    return (
      <VStack gap={1}>
        <Text weight="semibold">{line.label}</Text>
        <Text hasTabularNumbers>{line.key === 'sleep_after_idle_minutes'
          ? line.limit > 0 ? `After ${line.limit} min of inactivity` : 'Never' : quotaValue(line.limit, line.unit)}</Text>
      </VStack>
    )
  }
  const used = line.used ?? 0
  return (
    <VStack gap={1}>
      <HStack hAlign="between" gap={2}>
        <Text weight="semibold">{line.label}</Text>
        <Text type="supporting" hasTabularNumbers>
          {quotaValue(used, line.unit)} / {quotaValue(line.limit, line.unit)}
        </Text>
      </HStack>
      {line.state === 'unlimited' ? <Text type="supporting">Unlimited</Text> : (
        <ProgressBar label={line.label} isLabelHidden value={Math.min(used, line.limit)} max={Math.max(line.limit, 1)}
          variant={VARIANT[line.state as keyof typeof VARIANT] ?? 'accent'} />
      )}
      {line.state === 'warning' ? <Text type="supporting">Over 80% used this period.</Text> : null}
      {line.state === 'exceeded' ? <Text type="supporting">Limit reached. New deploys are blocked until the next period.</Text> : null}
    </VStack>
  )
}

export function UsageGrid({ lines, keys }: { lines: QuotaLine[]; keys?: string[] }) {
  const shown = keys ? lines.filter((l) => keys.includes(l.key)) : lines
  return (
    <Grid columns={{ minWidth: 260 }} gap={4}>
      {shown.map((l) => <Card key={l.key}><UsageMeter line={l} /></Card>)}
    </Grid>
  )
}
