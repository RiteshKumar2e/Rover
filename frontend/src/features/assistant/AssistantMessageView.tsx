import { useNavigate } from 'react-router-dom'
import { Check, Copy, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { ChatMessage, ChatMessageBubble } from '@astryxdesign/core/Chat'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Markdown } from '@astryxdesign/core/Markdown'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { TOOL_LABELS } from './assistantApi'

function Code({ code, language }: { code: string; language?: string }) {
  return <CodeBlock code={code} language={language || 'plaintext'} width="100%" isWrapped hasCopyButton />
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
        <ChatMessageBubble><Text style={{ whiteSpace: 'pre-wrap' }}>{content}</Text></ChatMessageBubble>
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
    <ChatMessage sender="assistant" name="Rover AI Assistant">
      <ChatMessageBubble variant="ghost" width="100%">
        <VStack gap={2}>
          {tools.length ? (
            <Text type="supporting" color="secondary">
              {tools.map((t) => TOOL_LABELS[t] ?? t).filter((v, i, a) => a.indexOf(v) === i).join(' · ')}
            </Text>
          ) : null}
          {content ? (
            <Markdown isStreaming={isStreaming} components={{ code: Code }}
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
          {isStreaming && status ? <Text type="supporting" color="secondary">{status}…</Text> : null}
          {stopped ? <Text type="supporting" color="secondary">Stopped.</Text> : null}
          {!isStreaming && content ? (
            <HStack gap={1}>
              <IconButton label={copied ? 'Copied' : 'Copy response'} size="sm" variant="ghost"
                icon={<Icon icon={copied ? Check : Copy} />} onClick={copy} />
              {onRegenerate ? (
                <IconButton label="Regenerate response" size="sm" variant="ghost" icon={<Icon icon={RefreshCw} />}
                  onClick={onRegenerate} />
              ) : null}
            </HStack>
          ) : null}
        </VStack>
      </ChatMessageBubble>
    </ChatMessage>
  )
}
