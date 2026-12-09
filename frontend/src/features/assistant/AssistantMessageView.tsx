import { Children, isValidElement, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertTriangle, Check, CircleAlert, CircleCheck, Copy, Info, RefreshCw, Search, SquareTerminal, Wrench,
  type LucideIcon,
} from 'lucide-react'
import { Card } from '@astryxdesign/core/Card'
import { ChatMessage, ChatMessageBubble } from '@astryxdesign/core/Chat'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Markdown } from '@astryxdesign/core/Markdown'
import { Spinner } from '@astryxdesign/core/Spinner'
import { StackItem } from '@astryxdesign/core/Stack'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { TOOL_LABELS } from './assistantApi'

/** Plain text of rendered Markdown children, used to recognise section headings and callouts. */
function textOf(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(textOf).join('')
  if (isValidElement<{ children?: ReactNode }>(node)) return textOf(node.props.children)
  return ''
}

function Code({ code, language }: { code: string; language?: string }) {
  return <CodeBlock code={code} language={language || 'plaintext'} width="100%" isWrapped hasCopyButton />
}

/** The sections the assistant uses to answer an error get an icon, so a diagnosis reads at a glance. */
const SECTIONS: [RegExp, LucideIcon, 'error' | 'accent' | 'success' | 'secondary'][] = [
  [/^error summary/i, CircleAlert, 'error'],
  [/^root cause/i, Search, 'secondary'],
  [/^(recommended )?fix/i, Wrench, 'accent'],
  [/^commands?\b/i, SquareTerminal, 'secondary'],
  [/^verif/i, CircleCheck, 'success'],
]

function SectionHeading({ children }: { level: number; children: ReactNode }) {
  const text = textOf(children).trim()
  const match = SECTIONS.find(([re]) => re.test(text))
  return (
    <HStack gap={2} vAlign="center">
      {match ? <Icon icon={match[1]} color={match[2]} size="sm" /> : null}
      <Text weight="semibold" as="h3">{children}</Text>
    </HStack>
  )
}

/** "> **Warning:** …" and "> **Note:** …" become callouts; any other quote is a quiet note. */
function Callout({ children }: { children: ReactNode }) {
  const warning = /^(warning|caution|important|danger)\b/.test(textOf(children).trim().toLowerCase())
  return (
    <Card padding={3} variant={warning ? 'orange' : 'muted'}>
      <HStack gap={2} vAlign="start">
        <Icon icon={warning ? AlertTriangle : Info} color={warning ? 'warning' : 'secondary'} size="sm" />
        <StackItem size="fill">{Children.toArray(children)}</StackItem>
      </HStack>
    </Card>
  )
}

const MARKDOWN_COMPONENTS = { code: Code, heading: SectionHeading, blockquote: Callout }

function toolSummary(tools: string[]): string {
  return tools.map((t) => TOOL_LABELS[t] ?? t).filter((v, i, a) => a.indexOf(v) === i).join(' · ')
}

/** One message. Assistant text is Markdown (no raw HTML; unsafe link schemes are dropped by the renderer). */
export function AssistantMessageView({ role, content, tools = [], stopped, isStreaming, status, onRegenerate }: {
  role: 'user' | 'assistant'
  content: string
  tools?: string[]
  stopped?: boolean
  isStreaming?: boolean
  status?: string
  onRegenerate?: () => void
}) {
  const navigate = useNavigate()
  const [copied, setCopied] = useState(false)
  if (role === 'user') {
    return (
      <ChatMessage sender="user">
        <ChatMessageBubble>
          <Text style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{content}</Text>
        </ChatMessageBubble>
      </ChatMessage>
    )
  }
  const copy = () => {
    void navigator.clipboard?.writeText(content).then(() => {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    })
  }
  return (
    <ChatMessage sender="assistant" name="Rover AI"
      metadata={tools.length ? <Text type="supporting" color="secondary">{toolSummary(tools)}</Text> : undefined}>
      <ChatMessageBubble variant="ghost" width="100%">
        <VStack gap={2}>
          {content ? (
            <Markdown isStreaming={isStreaming} density="compact" components={MARKDOWN_COMPONENTS}
              onLinkClick={(href, e) => {
                if (href.startsWith('/')) { // Rover pages open inside the app
                  e.preventDefault()
                  navigate(href)
                  return false
                }
              }}>
              {content}
            </Markdown>
          ) : null}
          {isStreaming && status ? (
            <HStack gap={2} vAlign="center">
              <Spinner size="sm" />
              <Text type="supporting" color="secondary">{status}…</Text>
            </HStack>
          ) : null}
          {stopped ? <Text type="supporting" color="secondary">Stopped before the answer was finished.</Text> : null}
          {!isStreaming && content ? (
            <HStack gap={1}>
              <IconButton label={copied ? 'Copied' : 'Copy response'} tooltip={copied ? 'Copied' : 'Copy response'}
                size="sm" variant="ghost" icon={<Icon icon={copied ? Check : Copy} />} onClick={copy} />
              {onRegenerate ? (
                <IconButton label="Regenerate response" tooltip="Regenerate response" size="sm" variant="ghost"
                  icon={<Icon icon={RefreshCw} />} onClick={onRegenerate} />
              ) : null}
            </HStack>
          ) : null}
        </VStack>
      </ChatMessageBubble>
    </ChatMessage>
  )
}
