import { useEffect, useRef } from 'react'
import { VStack } from '@astryxdesign/core/VStack'

/** Cloudflare Turnstile widget. Renders nothing unless VITE_TURNSTILE_SITE_KEY is set. */
export const TURNSTILE_SITE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined
const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

interface TurnstileApi {
  render: (el: HTMLElement, opts: {
    sitekey: string; callback: (t: string) => void; 'expired-callback': () => void
    'error-callback': () => void; 'timeout-callback': () => void
  }) => string
  remove: (id: string) => void
}
declare global {
  interface Window { turnstile?: TurnstileApi }
}

function loadScript(): Promise<void> {
  if (window.turnstile) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${SCRIPT}"]`)
    const s = existing ?? document.createElement('script')
    s.addEventListener('load', () => resolve())
    s.addEventListener('error', () => reject(new Error('Turnstile failed to load')))
    if (!existing) {
      s.src = SCRIPT
      s.async = true
      document.head.appendChild(s)
    }
  })
}

/** `onError` fires when the widget can't load or can't verify (e.g. the site key doesn't allow this domain). */
export function Turnstile({ onToken, onError, enabled = true }: {
  onToken: (token: string | null) => void; onError?: () => void; enabled?: boolean
}) {
  const box = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!TURNSTILE_SITE_KEY || !enabled) return
    let id: string | null = null
    let cancelled = false
    const fail = () => { onToken(null); onError?.() }
    loadScript().then(() => {
      if (cancelled || !box.current || !window.turnstile) return
      id = window.turnstile.render(box.current, {
        sitekey: TURNSTILE_SITE_KEY, callback: onToken, 'expired-callback': () => onToken(null),
        'error-callback': fail, 'timeout-callback': fail,
      })
    }).catch(fail)
    return () => {
      cancelled = true
      if (id && window.turnstile) window.turnstile.remove(id)
    }
  }, [onToken, onError, enabled])
  if (!TURNSTILE_SITE_KEY || !enabled) return null
  return <VStack ref={box} minHeight={65} />
}
