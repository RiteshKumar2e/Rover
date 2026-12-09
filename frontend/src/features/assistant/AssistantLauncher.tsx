import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Maximize2, Sparkles } from 'lucide-react'
import { Button } from '@astryxdesign/core/Button'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Popover } from '@astryxdesign/core/Popover'
import { StackItem } from '@astryxdesign/core/Stack'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { AssistantChat } from './AssistantChat'

/** Floating "Ask AI" button in the bottom-right corner of every dashboard page; opens the assistant in a panel.
 *  The panel stays open while you move around the dashboard (no light dismiss) and keeps its conversation. */
export function AssistantLauncher() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const [isOpen, setOpen] = useState(false)
  if (pathname.startsWith('/dashboard/assistant')) return null // the full page is already open
  return (
    <Popover
      isOpen={isOpen}
      onOpenChange={setOpen}
      placement="above"
      alignment="end"
      width="min(28rem, calc(100vw - 2rem))"
      padding={3}
      label="Rover AI Assistant"
      isModal={false}
      hasLightDismiss={false}
      hasCloseButton
      closeButtonLabel="Close assistant"
      content={
        <VStack gap={2} height="min(40rem, calc(100dvh - 9rem))">
          <HStack gap={2} vAlign="center">
            <Icon icon={Sparkles} color="accent" />
            <StackItem size="fill"><Text weight="semibold">Rover AI Assistant</Text></StackItem>
            <IconButton label="Open full page" size="sm" variant="ghost" icon={<Icon icon={Maximize2} />}
              onClick={() => { setOpen(false); navigate('/dashboard/assistant') }} />
          </HStack>
          <StackItem size="fill">{isOpen ? <AssistantChat variant="panel" /> : null}</StackItem>
        </VStack>
      }>
      {(trigger) => (
        <Button ref={trigger.ref} onClick={() => trigger.onClick()} aria-haspopup={trigger['aria-haspopup']}
          aria-expanded={trigger['aria-expanded']} aria-controls={trigger['aria-controls']}
          className="rover-assistant-launcher" variant="primary" label="Ask AI" icon={<Icon icon={Sparkles} />} />
      )}
    </Popover>
  )
}
