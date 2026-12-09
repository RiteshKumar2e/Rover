import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ME, renderRoute } from './utils'

const sse = (...events: unknown[]) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function stub(configured = true) {
  const calls: { method: string; url: string; body?: string }[] = []
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = (init?.method ?? 'GET').toUpperCase()
    calls.push({ method, url, body: typeof init?.body === 'string' ? init.body : undefined })
    if (url.startsWith('/api/auth/session')) return json({ authenticated: true, me: ME })
    if (url.startsWith('/api/assistant/status')) return json({ configured, model: configured ? 'test-model' : null, max_message_chars: 6000 })
    if (method === 'GET' && url === '/api/assistant/conversations') return json([])
    if (method === 'POST' && url === '/api/assistant/conversations') {
      return json({ id: 'c1', title: 'New conversation', organization_id: null, created_at: '2026-12-09T00:00:00Z', updated_at: '2026-12-09T00:00:00Z' }, 201)
    }
    if (method === 'POST' && url === '/api/assistant/conversations/c1/messages') {
      const text = sse(
        { type: 'tool', name: 'get_build_logs', label: 'Reading build logs' },
        { type: 'delta', text: 'The build failed with `next: not found`.\n\n' },
        { type: 'delta', text: '```bash\nnpm ci\n```' },
        { type: 'done', message: { id: 'm2', role: 'assistant', content: 'The build failed with `next: not found`.\n\n```bash\nnpm ci\n```',
          created_at: '2026-12-09T00:00:01Z', tools: ['get_build_logs'], stopped: false, model: 'test-model' } },
      )
      return new Response(text, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
    }
    return json({ detail: 'Not mocked' }, 404)
  }))
  return calls
}

afterEach(() => {
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

describe('Rover AI Assistant page', () => {
  it('sends a suggested prompt and renders the streamed, tool-grounded answer', async () => {
    const calls = stub()
    renderRoute('/dashboard/assistant')
    await userEvent.click(await screen.findByRole('button', { name: 'Diagnose my latest deployment.' }, { timeout: 20000 }))
    expect(await screen.findByText(/The build failed with/)).toBeInTheDocument()
    expect(screen.getAllByText('Read build logs').length).toBeGreaterThan(0)
    expect(screen.getByText('npm ci')).toBeInTheDocument()
    const sent = calls.find((c) => c.url === '/api/assistant/conversations/c1/messages')
    expect(JSON.parse(sent?.body ?? '{}')).toEqual({ content: 'Diagnose my latest deployment.' })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Regenerate response' })).toBeInTheDocument())
  })

  it('explains when the assistant is not configured and disables prompts', async () => {
    stub(false)
    renderRoute('/dashboard/assistant')
    expect(await screen.findByText('Rover AI is not set up on this installation yet.', undefined, { timeout: 20000 })).toBeInTheDocument()
    const prompt = screen.getByRole('button', { name: 'Help me deploy Next.js.' })
    expect(prompt.hasAttribute('disabled') || prompt.getAttribute('aria-disabled') === 'true').toBe(true)
  })
  it('opens from the floating Ask AI button on any dashboard page', async () => {
    stub()
    renderRoute('/dashboard/settings')
    await userEvent.click(await screen.findByRole('button', { name: 'Ask AI' }, { timeout: 20000 }))
    expect(await screen.findByText('How can I help?')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Explain my build logs.' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Close Rover AI' }))
    expect(await screen.findByRole('button', { name: 'Ask AI' })).toBeInTheDocument()
  })
})
