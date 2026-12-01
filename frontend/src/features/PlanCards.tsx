import { useQuery } from '@tanstack/react-query'
import { Badge } from '@astryxdesign/core/Badge'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Divider } from '@astryxdesign/core/Divider'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { QueryState } from '../components/QueryState'
import { get } from '../services/api'
import { quotaValue } from '../services/format'
import type { Plan } from '../types/api'

/** Plans and limits come from the server's plan/entitlement tables; nothing is hardcoded here. */
export function PlanCards() {
  const plans = useQuery({ queryKey: ['plans'], queryFn: () => get<Plan[]>('/api/plans') })
  return (
    <QueryState query={plans} rows={2}>
      {(data) => (
        <Grid columns={{ minWidth: 300 }} gap={4}>
          {data.map((plan) => (
            <Card key={plan.id} padding={6}>
              <VStack gap={4}>
                <VStack gap={1}>
                  <HStack gap={2} vAlign="center">
                    <Heading level={3}>{plan.name}</Heading>
                    <Badge variant={plan.is_available ? 'success' : 'neutral'}
                      label={plan.is_available ? 'Available' : 'Proposed'} />
                  </HStack>
                  <Text color="secondary">{plan.description}</Text>
                </VStack>
                <Text size="2xl" weight="semibold">
                  {plan.price_cents_monthly === 0
                    ? plan.is_available ? 'Free' : 'Pricing not set'
                    : `$${(plan.price_cents_monthly / 100).toFixed(0)} / month`}
                </Text>
                <Divider />
                <MetadataList label={{ position: 'start', width: 200 }}>
                  {plan.entitlements.map((e) => (
                    <MetadataListItem key={e.key} label={e.label}>
                      <Text hasTabularNumbers>
                        {e.key === 'sleep_after_idle_minutes'
                          ? e.value > 0 ? `After ${e.value} min idle` : 'Never'
                          : `${quotaValue(e.value, e.unit)}${e.key === 'instance_hours' && e.value > 0 ? ' / month, shared' : ''}`}
                      </Text>
                    </MetadataListItem>
                  ))}
                </MetadataList>
                {plan.is_available ? (
                  <Button label="Start deploying" variant="primary" href="/register" />
                ) : (
                  <Button label="Not yet available" isDisabled />
                )}
              </VStack>
            </Card>
          ))}
        </Grid>
      )}
    </QueryState>
  )
}
