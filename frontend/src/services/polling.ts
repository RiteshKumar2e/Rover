import type { Query } from '@tanstack/react-query'
import { ApiError } from './api'

const MAX_POLL_MS = 5 * 60_000

/**
 * A refetch interval that backs off while the query is failing: every consecutive failed poll doubles
 * the wait (up to 5 minutes), so a backend hiccup is not hammered by every open page at full rate.
 * Normal cadence returns as soon as a poll succeeds.
 */
export function poll(ms: number) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return <Q extends Query<any, any, any, any>>(query: Q): number => {
    const failures = query.state.status === 'error' ? Math.max(1, query.state.fetchFailureCount) : 0
    return failures ? Math.min(ms * 2 ** failures, MAX_POLL_MS) : ms
  }
}

/** Retry only server/network failures, at most twice. */
export function shouldRetry(count: number, err: unknown): boolean {
  return !(err instanceof ApiError && err.status < 500) && count < 2
}

/** Exponential backoff with jitter (2 s, 4 s … up to 30 s), so many tabs do not retry in lockstep. */
export function retryDelay(attempt: number): number {
  const base = Math.min(2000 * 2 ** attempt, 30_000)
  return base / 2 + Math.random() * (base / 2)
}

/** A server timestamp never shown as "in 5 seconds" because of small clock differences. */
export function notFuture(iso: string | null | undefined): string | null {
  if (!iso) return null
  return new Date(iso).getTime() > Date.now() ? new Date().toISOString() : iso
}
