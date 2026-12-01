import { useEffect, useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { Text } from '@astryxdesign/core/Text'

/**
 * Cookies & analytics consent.
 * Rover itself sets one strictly necessary cookie (the sign-in session). Analytics is optional,
 * privacy-friendly (Plausible-compatible script), configured with VITE_ANALYTICS_SCRIPT_URL and
 * VITE_ANALYTICS_DOMAIN, and is loaded only after the visitor accepts.
 */
const SCRIPT_URL = import.meta.env.VITE_ANALYTICS_SCRIPT_URL as string | undefined
const DOMAIN = import.meta.env.VITE_ANALYTICS_DOMAIN as string | undefined
export const ANALYTICS_ENABLED = Boolean(SCRIPT_URL && DOMAIN)
const KEY = 'rover.consent.v1'
const EVENT = 'rover-consent'

type Choice = 'accepted' | 'declined' | 'acknowledged'

function read(): Choice | null {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'accepted' || v === 'declined' || v === 'acknowledged' ? v : null
  } catch {
    return null
  }
}

function loadAnalytics() {
  if (!ANALYTICS_ENABLED || document.querySelector('script[data-rover-analytics]')) return
  const s = document.createElement('script')
  s.defer = true
  s.src = SCRIPT_URL as string
  s.dataset.domain = DOMAIN as string
  s.dataset.roverAnalytics = 'true'
  document.head.appendChild(s)
}

export function consentChoice(): Choice | null {
  return read()
}

export function setConsent(choice: Choice) {
  try {
    localStorage.setItem(KEY, choice)
  } catch {
    /* storage blocked: banner shows again next visit */
  }
  if (choice === 'accepted') loadAnalytics()
  window.dispatchEvent(new Event(EVENT))
}

/** Call once at startup: loads analytics if previously accepted. */
export function initAnalytics() {
  if (read() === 'accepted') loadAnalytics()
}

export function ConsentBanner() {
  const [choice, setChoice] = useState<Choice | null>(read)
  useEffect(() => {
    const sync = () => setChoice(read())
    window.addEventListener(EVENT, sync)
    return () => window.removeEventListener(EVENT, sync)
  }, [])
  if (choice) return null
  return (
    <Banner
      status="info"
      container="section"
      title={ANALYTICS_ENABLED ? 'Cookies and analytics' : 'Cookies'}
      description={
        <Text>
          Rover uses one essential cookie to keep you signed in.
          {ANALYTICS_ENABLED ? ' With your permission we also collect anonymous usage statistics.' : ''}{' '}
          <Link href="/legal/privacy">Privacy policy</Link>
        </Text>
      }
      endContent={
        ANALYTICS_ENABLED ? (
          <HStack gap={2}>
            <Button label="Decline" size="sm" onClick={() => setConsent('declined')} />
            <Button label="Accept" size="sm" variant="primary" onClick={() => setConsent('accepted')} />
          </HStack>
        ) : (
          <Button label="Got it" size="sm" onClick={() => setConsent('acknowledged')} />
        )
      }
    />
  )
}
