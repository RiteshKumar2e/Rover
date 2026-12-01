/** Thin fetch wrapper. Session is an HttpOnly cookie; every mutation sends the CSRF header. */
const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? ''

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function messageFrom(body: unknown, fallback: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: string; loc?: unknown[] }
      const field = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1]) : ''
      return `${field ? field + ': ' : ''}${(first.msg ?? fallback).replace(/^Value error, /, '')}`
    }
  }
  return fallback
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init
  const res = await fetch(BASE + path, {
    credentials: 'include',
    ...rest,
    headers: {
      'X-Rover-Client': 'web',
      ...(json !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...headers,
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  })
  if (res.status === 204) return undefined as T
  const text = await res.text()
  const body: unknown = text ? safeJson(text) : null
  if (!res.ok) throw new ApiError(res.status, messageFrom(body, `Request failed (${res.status})`))
  return body as T
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export const get = <T,>(path: string) => api<T>(path)
export const post = <T,>(path: string, json?: unknown) => api<T>(path, { method: 'POST', json: json ?? {} })
export const put = <T,>(path: string, json: unknown) => api<T>(path, { method: 'PUT', json })
export const patch = <T,>(path: string, json: unknown) => api<T>(path, { method: 'PATCH', json })
export const del = <T,>(path: string) => api<T>(path, { method: 'DELETE' })

export function wsUrl(path: string): string {
  const origin = BASE || window.location.origin
  return origin.replace(/^http/, 'ws') + path
}

export function downloadUrl(path: string): string {
  return BASE + path
}
