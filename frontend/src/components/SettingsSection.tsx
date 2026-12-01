import type { ReactNode } from 'react'
import { Card } from '@astryxdesign/core/Card'
import { Divider } from '@astryxdesign/core/Divider'
import { HStack } from '@astryxdesign/core/HStack'
import { Heading } from '@astryxdesign/core/Heading'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'

/** Settings row: what the section is for on the left, its controls on the right. Stacks on narrow screens. */
export function SettingsSection({ title, description, children }: {
  title: string
  description?: ReactNode
  children: ReactNode
}) {
  return (
    <VStack gap={5}>
      <HStack gap={6} vAlign="start" wrap="wrap">
        <VStack gap={1} width={240}>
          <Heading level={3}>{title}</Heading>
          {description ? <Text type="supporting">{description}</Text> : null}
        </VStack>
        <VStack width="min(100%, 640px)">
          <Card>
            <VStack gap={4}>{children}</VStack>
          </Card>
        </VStack>
      </HStack>
      <Divider />
    </VStack>
  )
}
