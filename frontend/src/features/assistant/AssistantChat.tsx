import { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, Box, Check, ChevronDown, FileText, Globe, Maximize2, MessageSquarePlus, Pencil, Rocket,
  Trash2, X, Zap, type LucideIcon,
} from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { ChatComposer, ChatLayout, ChatMessageList } from '@astryxdesign/core/Chat'
import { ClickableCard } from '@astryxdesign/core/ClickableCard'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { Divider } from '@astryxdesign/core/Divider'
import { DropdownMenu, type DropdownMenuOption } from '@astryxdesign/core/DropdownMenu'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { List, ListItem } from '@astryxdesign/core/List'
import { StackItem } from '@astryxdesign/core/Stack'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import {
  SUGGESTED_PROMPTS, TOOL_LABELS, streamAnswer, type AssistantMessage, type AssistantStatus, type Conversation,
  type ConversationDetail, type StreamEvent,
} from './assistantApi'
import { AssistantMessageView } from './AssistantMessageView'
import { RoverGlyph } from '../../components/RoverLogo'
import { useIsNarrow } from '../../lib/useIsNarrow'
import { ApiError, del, get, patch, post } from '../../services/api'

const ACTIVE_KEY = 'rover-assistant-conversation'
const PROMPT_ICONS: LucideIcon[] = [Activity, Rocket, FileText, Box, Globe, Zap]

interface Draft { text: string; status: string; tools: string[] }

/** The whole assistant: conversations, streaming answers, stop, regenerate, rename and delete.
 *  `panel` is the side drawer (its own header, history menu); `page` is the full-page workspace with a history
 *  sidebar and, on wide screens, a context column. Both share the open conversation through sessionStorage. */
export function AssistantChat({ variant = 'page', onClose, onExpand }: {
  variant?: 'page' | 'panel'
  onClose?: () => void
  onExpand?: () => void
}) {
  const qc = useQueryClient()
  const isPanel = variant === 'panel'
  const narrow = useIsNarrow() || isPanel
  const wide = !useIsNarrow(1280)
  const tiny = useIsNarrow(420)
  const status = useQuery({ queryKey: ['assistant-status'], queryFn: () => get<AssistantStatus>('/api/assistant/status') })
  const conversations = useQuery({
    queryKey: ['assistant-conversations'], queryFn: () => get<Conversation[]>('/api/assistant/conversations'),
  })
  const [activeId, setActiveIdState] = useState<string | null>(null)
  const setActiveId = useCallback((id: string | null) => {
    setActiveIdState(id)
    // Shared by the drawer and the full page, so switching between them keeps the conversation.
    if (id) sessionStorage.setItem(ACTIVE_KEY, id)
    else sessionStorage.removeItem(ACTIVE_KEY)
  }, [])
  const [messages, setMessages] = useState<AssistantMessage[]>([])
  const [draft, setDraft] = useState<Draft | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [renaming, setRenaming] = useState<Conversation | null>(null)
  const [deleting, setDeleting] = useState<Conversation | null>(null)
  const abort = useRef<AbortController | null>(null)
  const streaming = draft !== null

  const open = useCallback(async (id: string) => {
    abort.current?.abort()
    setActiveId(id)
    setError(null)
    setDraft(null)
    try {
      const detail = await get<ConversationDetail>(`/api/assistant/conversations/${id}`)
      setMessages(detail.messages)
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) { // deleted elsewhere: start fresh
        setActiveId(null)
        setMessages([])
        return
      }
      setError(e instanceof ApiError ? e.message : 'Could not open the conversation')
    }
  }, [setActiveId])

  useEffect(() => {
    const saved = sessionStorage.getItem(ACTIVE_KEY)
    if (saved) void open(saved)
    return () => abort.current?.abort()
  }, [open])

  const refreshList = () => qc.invalidateQueries({ queryKey: ['assistant-conversations'] })

  const run = async (conversationId: string, path: string, body: unknown) => {
    const controller = new AbortController()
    abort.current = controller
    setError(null)
    setDraft({ text: '', status: 'Thinking', tools: [] })
    let finished = false
    const onEvent = (e: StreamEvent) => {
      if (e.type === 'delta') setDraft((d) => d && { ...d, text: d.text + e.text, status: 'Writing' })
      else if (e.type === 'tool') setDraft((d) => d && { ...d, status: e.label, tools: [...d.tools, e.name] })
      else if (e.type === 'error') setError(e.message)
      else if (e.type === 'done') {
        finished = true
        setMessages((m) => [...m, e.message])
      }
    }
    try {
      await streamAnswer(path, body, onEvent, controller.signal)
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof ApiError ? e.message : 'The answer could not be loaded.')
    } finally {
      setDraft(null)
      abort.current = null
      if (!finished || controller.signal.aborted) {
        // Stopped or interrupted: the server stored what was written; show exactly that.
        try {
          const detail = await get<ConversationDetail>(`/api/assistant/conversations/${conversationId}`)
          setMessages(detail.messages)
        } catch { /* keep what is on screen */ }
      }
      void refreshList()
    }
  }

  const send = async (text: string) => {
    const content = text.trim()
    if (!content || streaming) return
    let id = activeId
    if (!id) {
      try {
        id = (await post<Conversation>('/api/assistant/conversations', {})).id
        setActiveId(id)
      } catch (e) {
        setError(e instanceof ApiError ? e.message : 'Could not start a conversation')
        return
      }
    }
    setInput('')
    setMessages((m) => [...m, { id: `pending-${Date.now()}`, role: 'user', content, created_at: new Date().toISOString(),
      tools: [], stopped: false, model: null }])
    await run(id, `/api/assistant/conversations/${id}/messages`, { content })
  }

  const regenerate = async () => {
    if (!activeId || streaming) return
    setMessages((m) => (m.length && m[m.length - 1].role === 'assistant' ? m.slice(0, -1) : m))
    await run(activeId, `/api/assistant/conversations/${activeId}/regenerate`, {})
  }

  const startNew = () => {
    abort.current?.abort()
    setActiveId(null)
    setMessages([])
    setDraft(null)
    setError(null)
  }

  const rename = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => patch(`/api/assistant/conversations/${id}`, { title }),
    onSuccess: () => { setRenaming(null); void refreshList() },
  })
  const remove = useMutation({
    mutationFn: (id: string) => del(`/api/assistant/conversations/${id}`),
    onSuccess: (_, id) => {
      setDeleting(null)
      if (id === activeId) startNew()
      void refreshList()
    },
  })

  const configured = status.data?.configured ?? true
  const maxChars = status.data?.max_message_chars ?? 6000
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')
  const list = conversations.data ?? []
  const activeConversation = list.find((c) => c.id === activeId) ?? null
  const hasMessages = messages.length > 0 || streaming

  const historyMenu = (
    <ConversationMenu list={list} active={activeConversation} isLoading={conversations.isLoading}
      onOpen={(id) => void open(id)} onNew={startNew}
      onRename={setRenaming} onDelete={setDeleting} />
  )

  const panelHeader = (
    <VStack gap={3} padding={4}>
      <HStack gap={3} vAlign="center">
        <Card padding={2} variant="muted">
          <Icon icon={RoverGlyph} />
        </Card>
        <StackItem size="fill">
          <VStack gap={0}>
            <Text weight="semibold">Rover AI</Text>
            <Text type="supporting" color="secondary">Developer support assistant</Text>
          </VStack>
        </StackItem>
        <HStack gap={1}>
          <IconButton label="New conversation" tooltip="New conversation" size="sm" variant="ghost"
            icon={<Icon icon={MessageSquarePlus} />} onClick={startNew} />
          {onExpand ? (
            <IconButton label="Open full workspace" tooltip="Open full workspace" size="sm" variant="ghost"
              icon={<Icon icon={Maximize2} />} onClick={onExpand} />
          ) : null}
          {onClose ? (
            <IconButton label="Close Rover AI" tooltip="Close (Esc)" size="sm" variant="ghost"
              icon={<Icon icon={X} />} onClick={onClose} />
          ) : null}
        </HStack>
      </HStack>
      <HStack gap={2} vAlign="center">
        <StackItem size="fill">{historyMenu}</StackItem>
        <WorkspaceIndicator isCompact={tiny} />
      </HStack>
    </VStack>
  )

  const historySidebar = (
    <Card padding={2} height="100%">
      <VStack gap={2} height="100%">
        <Button label="New conversation" icon={<Icon icon={MessageSquarePlus} />} onClick={startNew} width="100%" />
        <Text type="supporting" color="secondary" weight="semibold">Recent</Text>
        <StackItem size="fill" isScrollable>
          {list.length === 0 ? (
            <Text type="supporting" color="secondary">No conversations yet. Ask a question to start one.</Text>
          ) : (
            <List density="compact">
              {list.map((c) => (
                <ListItem key={c.id} label={c.title} isSelected={c.id === activeId}
                  description={<Timestamp value={c.updated_at} format="relative" />}
                  onClick={() => void open(c.id)}
                  endContent={c.id === activeId ? (
                    <HStack gap={0}>
                      <IconButton label="Rename conversation" tooltip="Rename" size="sm" variant="ghost"
                        icon={<Icon icon={Pencil} />} onClick={() => setRenaming(c)} />
                      <IconButton label="Delete conversation" tooltip="Delete" size="sm" variant="ghost"
                        icon={<Icon icon={Trash2} />} onClick={() => setDeleting(c)} />
                    </HStack>
                  ) : null} />
              ))}
            </List>
          )}
        </StackItem>
      </VStack>
    </Card>
  )

  const empty = (
    <VStack gap={5} hAlign="center" padding={isPanel ? 4 : 6}>
      <VStack gap={3} hAlign="center">
        <Card padding={3} variant="muted"><Icon icon={RoverGlyph} size="lg" /></Card>
        <Heading level={2} justify="center">How can I help?</Heading>
        <Text color="secondary" justify="center">
          Get help with deployments, build errors, infrastructure and your services.
        </Text>
      </VStack>
      <Grid columns={{ minWidth: isPanel ? 170 : 220 }} gap={2} width="100%">
        {SUGGESTED_PROMPTS.map((p, i) => (
          <ClickableCard key={p} label={p} padding={3} isDisabled={!configured} onClick={() => void send(p)}
            height="100%">
            <HStack gap={2} vAlign="center" height="100%">
              <Icon icon={PROMPT_ICONS[i] ?? Rocket} color="accent" size="sm" />
              <StackItem size="fill"><Text>{p}</Text></StackItem>
            </HStack>
          </ClickableCard>
        ))}
      </Grid>
    </VStack>
  )

  const chat = (
    <ChatLayout
      density={isPanel ? 'compact' : 'balanced'}
      emptyState={hasMessages ? undefined : empty}
      composer={
        <ChatComposer value={input} onChange={setInput} onSubmit={(v) => void send(v)}
          placeholder={configured ? 'Ask about a deploy or an error…' : 'The assistant is not set up yet'}
          isDisabled={!configured} isStopShown={streaming} onStop={() => abort.current?.abort()}
          status={error ? { type: 'error', message: error }
            : input.length > maxChars ? { type: 'error', message: `Keep it under ${maxChars} characters (${input.length} now).` }
              : undefined}
          footerActions={
            <Text type="supporting" color="secondary" maxLines={1}>
              {input.length > maxChars * 0.8 ? `${input.length} / ${maxChars} · ` : 'Read-only · '}Shift+Enter for a new line
            </Text>
          } />
      }>
      {hasMessages ? (
        <ChatMessageList isStreaming={streaming}>
          {messages.map((m) => (
            <AssistantMessageView key={m.id} role={m.role} content={m.content} tools={m.tools} stopped={m.stopped}
              onRegenerate={m.id === lastAssistant?.id && !streaming && configured ? () => void regenerate() : undefined} />
          ))}
          {draft ? (
            <AssistantMessageView role="assistant" content={draft.text} tools={draft.tools} isStreaming status={draft.status} />
          ) : null}
        </ChatMessageList>
      ) : null}
    </ChatLayout>
  )

  const notConfigured = status.data && !status.data.configured ? (
    <Banner status="warning" title="Rover AI is not set up on this installation yet."
      description="The operator needs to set GROQ_API_KEY on the Rover server." />
  ) : null

  const dialogs = (
    <>
      {renaming ? (
        <RenameDialog conversation={renaming} isSaving={rename.isPending}
          error={rename.error instanceof ApiError ? rename.error.message : rename.error ? 'Could not rename' : null}
          onClose={() => setRenaming(null)} onSave={(title) => rename.mutate({ id: renaming.id, title })} />
      ) : null}
      {deleting ? (
        <Dialog isOpen onOpenChange={(o) => !o && setDeleting(null)} purpose="form" width={440}>
          <DialogHeader title="Delete this conversation?" onOpenChange={(o) => !o && setDeleting(null)} />
          <VStack gap={4} padding={4}>
            <Text>"{deleting.title}" and all its messages are deleted permanently.</Text>
            {remove.error ? <Banner status="error" title="Could not delete the conversation" /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="Cancel" onClick={() => setDeleting(null)} />
              <Button label="Delete" variant="destructive" isLoading={remove.isPending}
                onClick={() => remove.mutate(deleting.id)} />
            </HStack>
          </VStack>
        </Dialog>
      ) : null}
    </>
  )

  if (isPanel) {
    // One fixed-height column: header and composer stay put, only the message area scrolls.
    return (
      <VStack height="100%">
        {panelHeader}
        <Divider />
        {notConfigured ? <VStack padding={3}>{notConfigured}</VStack> : null}
        <StackItem size="fill" className="rover-assistant-chat-slot">{chat}</StackItem>
        {dialogs}
      </VStack>
    )
  }

  const usedTools = [...new Set(messages.flatMap((m) => m.tools))]
  return (
    <VStack gap={3} height="100%">
      {notConfigured}
      {narrow ? (
        <>
          <HStack gap={2} vAlign="center">
            <StackItem size="fill">{historyMenu}</StackItem>
            <IconButton label="New conversation" tooltip="New conversation" variant="ghost"
              icon={<Icon icon={MessageSquarePlus} />} onClick={startNew} />
          </HStack>
          <StackItem size="fill" className="rover-assistant-chat-slot">{chat}</StackItem>
        </>
      ) : (
        <StackItem size="fill" className="rover-assistant-chat-slot">
          <HStack gap={4} height="100%">
            <VStack width="17rem" height="100%">{historySidebar}</VStack>
            <StackItem size="fill" className="rover-assistant-chat-slot">{chat}</StackItem>
            {wide ? <VStack width="16rem" height="100%"><ContextPanel tools={usedTools} /></VStack> : null}
          </HStack>
        </StackItem>
      )}
      {dialogs}
    </VStack>
  )
}

function WorkspaceIndicator({ isCompact = false }: { isCompact?: boolean }) {
  return (
    <HStack gap={1} vAlign="center">
      <StatusDot variant="success" label="Connected to your Rover workspace" tooltip="Connected to your Rover workspace" />
      {isCompact ? null : <Text type="supporting" color="secondary" maxLines={1}>Workspace connected</Text>}
    </HStack>
  )
}

/** Conversation history: titles with last activity, new, switch, rename and delete. */
function ConversationMenu({ list, active, isLoading, onOpen, onNew, onRename, onDelete }: {
  list: Conversation[]
  active: Conversation | null
  isLoading: boolean
  onOpen: (id: string) => void
  onNew: () => void
  onRename: (c: Conversation) => void
  onDelete: (c: Conversation) => void
}) {
  const recent: DropdownMenuOption[] = list.length
    ? list.slice(0, 20).map((c) => ({
      id: c.id, label: c.title, onClick: () => onOpen(c.id),
      description: <Timestamp value={c.updated_at} format="relative" />,
      endContent: c.id === active?.id ? <Icon icon={Check} color="accent" size="sm" /> : undefined,
    }))
    : [{ id: 'none', label: isLoading ? 'Loading…' : 'No conversations yet', isDisabled: true }]
  const items: DropdownMenuOption[] = [
    { id: 'new', label: 'New conversation', icon: MessageSquarePlus, onClick: onNew },
    { type: 'section', id: 'recent', title: 'Recent', items: recent as never },
    ...(active ? [
      { type: 'divider' } as const,
      { id: 'rename', label: 'Rename conversation', icon: Pencil, onClick: () => onRename(active) },
      { id: 'delete', label: 'Delete conversation', icon: Trash2, variant: 'destructive' as const, onClick: () => onDelete(active) },
    ] : []),
  ]
  return (
    <DropdownMenu items={items} menuWidth="min(22rem, calc(100vw - 2rem))" menuMaxHeight={420} alignment="start"
      button={{ label: active?.title ?? 'New conversation', size: 'sm', variant: 'secondary',
        endContent: <Icon icon={ChevronDown} size="sm" />, tooltip: 'Conversation history' }}
      hasChevron={false} />
  )
}

/** Full-page only: what the assistant looked at in this conversation, and what it can and cannot do. */
function ContextPanel({ tools }: { tools: string[] }) {
  return (
    <Card padding={4} height="100%">
      <VStack gap={4}>
        <VStack gap={1}>
          <Text weight="semibold">Context</Text>
          <WorkspaceIndicator />
        </VStack>
        <VStack gap={2}>
          <Text type="supporting" color="secondary" weight="semibold">Read in this conversation</Text>
          {tools.length ? (
            <List density="compact">
              {tools.map((t) => <ListItem key={t} label={TOOL_LABELS[t] ?? t} />)}
            </List>
          ) : (
            <Text type="supporting" color="secondary">Nothing yet. Ask about a service and Rover AI reads its logs and settings.</Text>
          )}
        </VStack>
        <VStack gap={1}>
          <Text type="supporting" color="secondary" weight="semibold">Access</Text>
          <Text type="supporting" color="secondary">
            Read-only. Rover AI never redeploys, restarts or changes settings, and never sees environment variable values.
          </Text>
        </VStack>
      </VStack>
    </Card>
  )
}

function RenameDialog({ conversation, isSaving, error, onClose, onSave }: {
  conversation: Conversation
  isSaving: boolean
  error: string | null
  onClose: () => void
  onSave: (title: string) => void
}) {
  const [title, setTitle] = useState(conversation.title)
  return (
    <Dialog isOpen onOpenChange={(o) => !o && onClose()} purpose="form" width={440}>
      <DialogHeader title="Rename conversation" onOpenChange={(o) => !o && onClose()} />
      <VStack gap={4} padding={4}>
        <TextInput label="Title" value={title} onChange={setTitle} />
        {error ? <Banner status="error" title={error} /> : null}
        <HStack gap={2} hAlign="end">
          <Button label="Cancel" onClick={onClose} />
          <Button label="Save" variant="primary" isLoading={isSaving} isDisabled={!title.trim()}
            onClick={() => onSave(title.trim())} />
        </HStack>
      </VStack>
    </Dialog>
  )
}
