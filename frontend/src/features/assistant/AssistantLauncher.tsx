import { useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Sparkles, X } from 'lucide-react'
import { Button } from '@astryxdesign/core/Button'
import { Divider } from '@astryxdesign/core/Divider'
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
  const [isOpen, setOpen] = useState(false)
  if (pathname.startsWith('/dashboard/assistant')) return null // the full page is already open
  return (
    <Popover
      isOpen={isOpen}
      onOpenChange={setOpen}
      placement="above"
      alignment="end"
      width="min(26rem, calc(100vw - 2rem))"
      padding={0}
      label="Rover AI Assistant"
      isModal={false}
      hasLightDismiss={false}
      content={
        <VStack height="min(38rem, calc(100dvh - 8rem))">
          <HStack gap={3} vAlign="center" padding={3}>
            <Icon icon={Sparkles} color="accent" size="lg" />
            <StackItem size="fill">
              <VStack gap={0}>
                <Text weight="semibold">Rover AI</Text>
                <Text type="supporting" color="secondary">Reads your services and logs · never changes anything</Text>
              </VStack>
            </StackItem>
            <IconButton label="Close assistant" size="sm" variant="ghost" icon={<Icon icon={X} />}
              onClick={() => setOpen(false)} />
          </HStack>
          <Divider />
          <StackItem size="fill">
            <VStack padding={3} height="100%">
              {isOpen ? <AssistantChat variant="panel" /> : null}
            </VStack>
          </StackItem>
        </VStack>
      }>
      {(trigger) => (
        <Button ref={trigger.ref} onClick={() => trigger.onClick()} aria-haspopup={trigger['aria-haspopup']}
          aria-expanded={trigger['aria-expanded']} aria-controls={trigger['aria-controls']}
          className="rover-assistant-launcher" variant="primary" size="lg" elevation="high"
          label={isOpen ? 'Close' : 'Ask AI'} icon={<Icon icon={isOpen ? X : Sparkles} />} />
      )}
    </Popover>
  )
}
