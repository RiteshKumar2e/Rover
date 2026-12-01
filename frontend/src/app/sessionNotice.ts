/** One-shot notice shown on the sign-in page after a session ended without the user signing out. */
const KEY = 'rover.session-notice'
let signingOut = false

export function markSignedOut() {
  signingOut = true
  setTimeout(() => { signingOut = false }, 3000)
}

/** True for a few seconds after the user chose Sign out (guards send them home, not to sign-in). */
export function isSigningOut() {
  return signingOut
}

export function markSessionExpired() {
  if (signingOut) return
  try { sessionStorage.setItem(KEY, 'expired') } catch { /* storage unavailable */ }
}

export function takeSessionNotice(): string | null {
  try {
    const v = sessionStorage.getItem(KEY)
    sessionStorage.removeItem(KEY)
    return v === 'expired' ? 'Your session ended. Please sign in again.' : null
  } catch {
    return null
  }
}
