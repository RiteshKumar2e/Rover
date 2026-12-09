import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { Button } from '@astryxdesign/core/Button'
import { Drawer } from '@astryxdesign/core/Drawer'
import { Icon } from '@astryxdesign/core/Icon'
import { AssistantChat } from './AssistantChat'
import { useIsNarrow } from '../../lib/useIsNarrow'

/** "Ask AI" in the bottom-right corner of every dashboard page; opens Rover AI in a right-side drawer.
 *  On desktop the drawer is non-modal so the dashboard stays usable; on phones it is a full-screen modal sheet.
 *  Escape closes it, and the open conversation carries over to the full workspace page. */
export function AssistantLauncher() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const phone = useIsNarrow(640)
  const [isOpen, setOpen] = useState(false)
  if (pathname.startsWith('/dashboard/assistant')) return null // the full workspace is already open
  return (
    <>
      {isOpen ? null : (
        <Button className="rover-assistant-launcher" variant="secondary" label="Ask AI"
          icon={<Icon icon={Sparkles} color="accent" />} aria-haspopup="dialog" onClick={() => setOpen(true)} />
      )}
      <Drawer isOpen={isOpen} onOpenChange={setOpen} label="Rover AI" side="end" width="min(30rem, 100vw)"
        padding={0} hasScrim={phone} experimental={{ isFullWidthOnMobile: true }} className="rover-assistant-drawer">
        {isOpen ? (
          <AssistantChat variant="panel" onClose={() => setOpen(false)}
            onExpand={() => { setOpen(false); navigate('/dashboard/assistant') }} />
        ) : null}
      </Drawer>
    </>
  )
}
