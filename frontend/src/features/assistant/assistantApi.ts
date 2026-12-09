/** Rover AI Assistant API: conversations (TanStack Query) and the streamed answer (fetch + SSE). */
import { ApiError } from '../../services/api'

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? ''

export interface AssistantStatus { configured: boolean; model: string | null; max_message_chars: number }
export interface Conversation { id: string; title: string; organization_id: string | null; created_at: string; updated_at: string }
export interface AssistantMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  tools: string[]
  stopped: boolean
  model: string | null
}
export interface ConversationDetail extends Conversation { messages: AssistantMessage[] }

export type StreamEvent =
  | { type: 'delta'; text: string }
  | { type: 'tool'; name: string; label: string }
  | { type: 'done'; message: AssistantMessage }
  | { type: 'error'; code: string; message: string }

export const SUGGESTED_PROMPTS = [
  'Diagnose my latest deployment.',
  'Help me deploy Next.js.',
  'Explain my build logs.',
  'Fix my Docker build.',
  'Configure a custom domain.',
  'Help with FastAPI deployment.',
]

export const TOOL_LABELS: Record<string, string> = {
  get_my_projects: 'Read your projects',
  get_my_services: 'Read your services',
  get_deployment_status: 'Checked deployment status',
  get_build_logs: 'Read build logs',
  get_runtime_logs: 'Read runtime logs',
  get_service_configuration: 'Read service settings',
  get_domain_status: 'Checked domains',
  get_usage_summary: 'Read usage and limits',
}

/** POST that answers with Server-Sent Events. Calls onEvent for each event until the stream ends or is aborted. */
export async function streamAnswer(path: string, body: unknown, onEvent: (e: StreamEvent) => void,
  signal: AbortSignal): Promise<void> {
  const res = await fetch(BASE + path, {
    method: 'POST',
    credentials: 'include',
    headers: { 'X-Rover-Client': 'web', 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body ?? {}),
    signal,
  })
  if (!res.ok || !res.body) {
    let message = `Request failed (${res.status})`
    try {
      const data = (await res.json()) as { detail?: unknown }
      if (typeof data.detail === 'string') message = data.detail
      else if (Array.isArray(data.detail) && data.detail[0]?.msg) message = String(data.detail[0].msg).replace(/^Value error, /, '')
    } catch { /* not JSON */ }
    throw new ApiError(res.status, message)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let cut: number
    while ((cut = buffer.indexOf('\n\n')) >= 0) {
      const frame = buffer.slice(0, cut)
      buffer = buffer.slice(cut + 2)
      for (const line of frame.split('\n')) {
        if (!line.startsWith('data: ')) continue
        try {
          onEvent(JSON.parse(line.slice(6)) as StreamEvent)
        } catch { /* ignore a malformed frame */ }
      }
    }
  }
}

/** Repairs headings the model sometimes mangles, so they render instead of showing raw "###":
 *  "**### Root cause**", "  ### Fix", "###Verify" and "## Fix:" all become proper headings.
 *  Lines inside fenced code blocks are left alone. */
export function normalizeMarkdown(text: string): string {
  let inFence = false
  return text.split('\n').map((line) => {
    if (/^\s*(```|~~~)/.test(line)) {
      inFence = !inFence
      return line
    }
    if (inFence) return line
    const wrapped = line.match(/^\s*(\*\*|__|\*|_)\s*(#{1,6})\s*(.+?)\s*\1\s*:?\s*$/)
    if (wrapped) return `${wrapped[2]} ${wrapped[3].replace(/:$/, '')}`
    const heading = line.match(/^\s*(?:(#{2,6})\s*|(#)\s+)([^#\s].*?)\s*$/)
    if (heading) return `${heading[1] ?? heading[2]} ${heading[3].replace(/^(\*\*|__)(.+)\1:?$/, '$2').replace(/:$/, '')}`
    if (/^\s*#{1,6}\s*$/.test(line)) return '' // a bare "##" left over from a broken heading
    return line
  }).join('\n')
}
