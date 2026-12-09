import { VStack } from '@astryxdesign/core/VStack'
import { PageHeader } from '../../components/PageHeader'
import { AssistantChat } from '../../features/assistant/AssistantChat'
import { usePageMeta } from '../../lib/usePageMeta'

export function AssistantPage() {
  usePageMeta('AI Assistant')
  return (
    <VStack gap={4} height="calc(100dvh - 12rem)" minHeight="20rem">
      <PageHeader title="AI Assistant"
        description="Deployment help grounded in Rover's documentation and your own services' logs and settings." />
      <AssistantChat variant="page" />
    </VStack>
  )
}
