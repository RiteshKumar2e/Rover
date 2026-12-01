import type { ReactNode } from 'react'
import { Card } from '@astryxdesign/core/Card'
import { Divider } from '@astryxdesign/core/Divider'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'

/** Settings row: what the section is for on the left, its controls on the right. Stacks on narrow screens. */
export function SettingsSection({ title, description, children, tone }: {
  title: string
  description?: ReactNode
  children: ReactNode
  tone?: 'danger'
}) {
  return (
    <VStack gap={5}>
      <Grid columns={{ minWidth: 260 }} gap={6}>
        <VStack gap={1}>
          <Heading level={3} color={tone === 'danger' ? 'error' : undefined}>{title}</Heading>
          {description ? <Text type="supporting">{description}</Text> : null}
        </VStack>
        <Card variant="outlined">
          <VStack gap={4}>{children}</VStack>
        </Card>
      </Grid>
      <Divider />
    </VStack>
  )
}
