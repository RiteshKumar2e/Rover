import { useNavigate } from 'react-router-dom'
import { Drawer } from '@astryxdesign/core/Drawer'
import { VStack } from '@astryxdesign/core/VStack'
import { PageHeader } from '../../components/PageHeader'
import { AssistantChat } from '../../features/assistant/AssistantChat'
import { useIsNarrow } from '../../lib/useIsNarrow'
import { usePageMeta } from '../../lib/usePageMeta'

/** The full Rover AI workspace: history sidebar, chat and (on wide screens) a context column.
 *  Phones have no room for that beside the dashboard header, so there it is the same full-screen panel
 *  the "Ask AI" button opens; closing it returns to the dashboard. */
export function AssistantPage() {
  usePageMeta('AI Assistant')
  const navigate = useNavigate()
  const phone = useIsNarrow(640)
  if (phone) {
    return (
      <Drawer isOpen onOpenChange={(o) => { if (!o) navigate('/dashboard') }} label="Rover AI" width="100vw"
        padding={0} experimental={{ isFullWidthOnMobile: true }} className="rover-assistant-drawer">
        <AssistantChat variant="panel" onClose={() => navigate('/dashboard')} />
      </Drawer>
    )
  }
  return (
    <VStack gap={4} height="calc(100dvh - 12rem)" minHeight="20rem">
      <PageHeader title="Rover AI"
        description="Developer support grounded in Rover's documentation and your own services' logs and settings." />
      <AssistantChat variant="page" />
    </VStack>
  )
}
