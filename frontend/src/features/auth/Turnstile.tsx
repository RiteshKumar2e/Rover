import { useEffect, useRef } from 'react'
import { VStack } from '@astryxdesign/core/VStack'

/** Cloudflare Turnstile widget. Renders nothing unless VITE_TURNSTILE_SITE_KEY is set. */
export const TURNSTILE_SITE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined
const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

interface TurnstileApi {
  render: (el: HTMLElement, opts: {
    sitekey: string; action?: string; callback: (t: string) => void; 'expired-callback': () => void
    'error-callback': () => void; 'timeout-callback': () => void
  }) => string
  reset: (id: string) => void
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

/** Form actions; the backend accepts a token only for the action of the form that sent it. */
export type TurnstileAction = 'signup' | 'password_reset' | 'contact'

/**
 * `onError` fires when the widget can't load or can't verify (e.g. the site key doesn't allow this domain).
 * Tokens are single-use: bump `resetKey` after every submit so a retry gets a fresh token.
 */
export function Turnstile({ onToken, onError, action, resetKey = 0, enabled = true }: {
  onToken: (token: string | null) => void; onError?: () => void; action: TurnstileAction; resetKey?: number
  enabled?: boolean
}) {
  const box = useRef<HTMLElement>(null)
  const widget = useRef<string | null>(null)
  useEffect(() => {
    if (!TURNSTILE_SITE_KEY || !enabled) return
    let cancelled = false
    const fail = () => { onToken(null); onError?.() }
    loadScript().then(() => {
      if (cancelled || !box.current || !window.turnstile) return
      widget.current = window.turnstile.render(box.current, {
        sitekey: TURNSTILE_SITE_KEY, action, callback: onToken, 'expired-callback': () => onToken(null),
        'error-callback': fail, 'timeout-callback': fail,
      })
    }).catch(fail)
    return () => {
      cancelled = true
      if (widget.current && window.turnstile) window.turnstile.remove(widget.current)
      widget.current = null
    }
  }, [onToken, onError, enabled, action])
  // A used token can't be verified again: clear it and let the widget produce a new one.
  useEffect(() => {
    if (!resetKey || !widget.current || !window.turnstile) return
    onToken(null)
    window.turnstile.reset(widget.current)
  }, [resetKey, onToken])
  if (!TURNSTILE_SITE_KEY || !enabled) return null
  return <VStack ref={box} minHeight={65} />
}
