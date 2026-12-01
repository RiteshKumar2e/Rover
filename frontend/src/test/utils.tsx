import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { vi } from 'vitest'
import { makeQueryClient, Providers } from '../app/Providers'
import { routes } from '../app/router'

type Handler = (url: string, init?: RequestInit) => { status?: number; body?: unknown } | undefined

/** Routes fetch() calls to handlers keyed by "METHOD /path" prefix; records every request. */
export function mockApi(handlers: Record<string, Handler | { status?: number; body?: unknown }>) {
  const calls: { method: string; url: string; init?: RequestInit }[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = (init?.method ?? 'GET').toUpperCase()
    calls.push({ method, url, init })
    const key = Object.keys(handlers)
      .sort((a, b) => b.length - a.length)
      .find((k) => {
        const [m, path] = k.split(' ')
        return m === method && url.startsWith(path)
      })
    const h = key ? handlers[key] : undefined
    const res = typeof h === 'function' ? h(url, init) : h
    if (!res) return new Response(JSON.stringify({ detail: 'Not mocked' }), { status: 404 })
    const status = res.status ?? 200
    return new Response(status === 204 ? null : JSON.stringify(res.body ?? {}), {
      status, headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return calls
}

export function renderRoute(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false, refetchOnWindowFocus: false } })
  const utils = render(
    <Providers client={client}>
      <RouterProvider router={router} />
    </Providers>,
  )
  return { ...utils, router }
}

export const ME = {
  user: { id: 'u1', email: 'ada@example.com', name: 'Ada', email_verified: true, is_admin: false, created_at: '2026-01-01T00:00:00Z' },
  organizations: [{ id: 'org1', name: "Ada's workspace", slug: 'ada', role: 'owner', is_personal: true }],
}
