import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { get, post } from '../services/api'
import { markSignedOut } from './sessionNotice'
import type { Me, Org } from '../types/api'

interface SessionValue {
  me: Me | null
  isLoading: boolean
  org: Org | null
  setOrgId: (id: string) => void
  refresh: () => Promise<unknown>
  logout: () => Promise<void>
}

const SessionContext = createContext<SessionValue | null>(null)
const ORG_KEY = 'rover.org'

function readOrg(): string | null {
  try {
    return localStorage.getItem(ORG_KEY)
  } catch {
    return null
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [orgId, setOrgIdState] = useState<string | null>(readOrg)
  const query = useQuery({
    queryKey: ['me'],
    // /api/auth/session answers 200 when signed out, so visitors see no failed request.
    queryFn: async () => (await get<{ authenticated: boolean; me: Me | null }>('/api/auth/session')).me,
    staleTime: 60_000,
    retry: false,
  })
  const me = query.data ?? null
  const org = me ? (me.organizations.find((o) => o.id === orgId) ?? me.organizations[0] ?? null) : null

  const setOrgId = useCallback((id: string) => {
    setOrgIdState(id)
    try {
      localStorage.setItem(ORG_KEY, id)
    } catch {
      /* storage unavailable: selection lasts for this tab only */
    }
  }, [])

  const logout = useCallback(async () => {
    // Order matters. 1) stop in-flight requests, 2) drop the user so protected pages unmount,
    // 3) end the server session, 4) clear cached data once nothing is observing it.
    // Clearing first made the still-mounted dashboard refetch with a dead cookie (401 burst).
    markSignedOut()
    await qc.cancelQueries()
    qc.setQueryData(['me'], null)
    try {
      await post('/api/auth/logout')
    } finally {
      setTimeout(() => qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }), 0)
    }
  }, [qc])

  const value = useMemo<SessionValue>(
    () => ({ me, isLoading: query.isLoading, org, setOrgId, refresh: query.refetch, logout }),
    [me, query.isLoading, org, setOrgId, query.refetch, logout],
  )
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession(): SessionValue {
  const ctx = useContext(SessionContext)
  if (!ctx) throw new Error('useSession must be used inside SessionProvider')
  return ctx
}

/** Org id for dashboard queries; dashboard routes are only rendered with an org present. */
export function useOrgId(): string {
  const { org } = useSession()
  return org?.id ?? ''
}
