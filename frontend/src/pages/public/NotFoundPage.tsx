import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'
import { Section } from '@astryxdesign/core/Section'
import { usePageMeta } from '../../hooks/usePageMeta'

export function NotFoundPage() {
  usePageMeta('Page not found', 'The page you were looking for does not exist.')
  return (
    <Section variant="transparent" padding={10}>
      <EmptyState headingLevel={1} title="Page not found"
        description="The page you were looking for does not exist or has moved."
        actions={<HStack gap={2}><Button label="Go home" variant="primary" href="/" /><Button label="Documentation" href="/docs" /></HStack>} />
    </Section>
  )
}
