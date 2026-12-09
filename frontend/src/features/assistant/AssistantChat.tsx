import { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MessageSquarePlus, Pencil, Sparkles, Trash2 } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { ChatComposer, ChatLayout, ChatMessageList } from '@astryxdesign/core/Chat'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Grid } from '@astryxdesign/core/Grid'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { List, ListItem } from '@astryxdesign/core/List'
import { Selector } from '@astryxdesign/core/Selector'
import { StackItem } from '@astryxdesign/core/Stack'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import {
  SUGGESTED_PROMPTS, streamAnswer, type AssistantMessage, type AssistantStatus, type Conversation,
  type ConversationDetail, type StreamEvent,
} from './assistantApi'
import { AssistantMessageView } from './AssistantMessageView'
import { useIsNarrow } from '../../lib/useIsNarrow'
import { ApiError, del, get, patch, post } from '../../services/api'

const ACTIVE_KEY = 'rover-assistant-conversation'

interface Draft { text: string; status: string; tools: string[] }

/** The whole assistant: conversations, streaming answers, stop, regenerate, rename and delete.
 *  `page` shows a conversation sidebar on wide screens; `panel` (the floating chat) always uses the compact picker. */
export function AssistantChat({ variant = 'page' }: { variant?: 'page' | 'panel' }) {
  const qc = useQueryClient()
  const narrow = useIsNarrow() || variant === 'panel'
  const status = useQuery({ queryKey: ['assistant-status'], queryFn: () => get<AssistantStatus>('/api/assistant/status') })
  const conversations = useQuery({
    queryKey: ['assistant-conversations'], queryFn: () => get<Conversation[]>('/api/assistant/conversations'),
  })
  const [activeId, setActiveIdState] = useState<string | null>(null)
  const setActiveId = useCallback((id: string | null) => {
    setActiveIdState(id)
    // Shared by the floating panel and the full page, so closing the panel keeps the conversation.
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
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')
  const list = conversations.data ?? []
  const activeConversation = list.find((c) => c.id === activeId) ?? null

  const sidebar = narrow ? (
    <HStack gap={1} vAlign="center">
      <StackItem size="fill">
        <Selector label="Conversation" isLabelHidden={variant === 'panel'} size={variant === 'panel' ? 'sm' : 'md'}
          value={activeId ?? undefined} placeholder="New conversation"
          options={list.map((c) => ({ value: c.id, label: c.title }))}
          onChange={(v) => { if (v) void open(v) }} />
      </StackItem>
      {activeConversation ? (
        <>
          <IconButton label="Rename conversation" size="sm" variant="ghost" icon={<Icon icon={Pencil} />}
            onClick={() => setRenaming(activeConversation)} />
          <IconButton label="Delete conversation" size="sm" variant="ghost" icon={<Icon icon={Trash2} />}
            onClick={() => setDeleting(activeConversation)} />
        </>
      ) : null}
      <IconButton label="New conversation" size="sm" variant="ghost" icon={<Icon icon={MessageSquarePlus} />}
        onClick={startNew} />
    </HStack>
  ) : (
    <Card padding={2} height="100%">
      <VStack gap={2} height="100%">
        <Button label="New conversation" icon={<Icon icon={MessageSquarePlus} />} onClick={startNew} width="100%" />
        <StackItem size="fill" isScrollable>
          {list.length === 0 ? (
            <Text type="supporting" color="secondary">Your conversations appear here.</Text>
          ) : (
            <List density="compact">
              {list.map((c) => (
                <ListItem key={c.id} label={c.title} isSelected={c.id === activeId}
                  description={<Timestamp value={c.updated_at} format="relative" />}
                  onClick={() => void open(c.id)}
                  endContent={c.id === activeId ? (
                    <HStack gap={0}>
                      <IconButton label="Rename conversation" size="sm" variant="ghost" icon={<Icon icon={Pencil} />}
                        onClick={() => setRenaming(c)} />
                      <IconButton label="Delete conversation" size="sm" variant="ghost" icon={<Icon icon={Trash2} />}
                        onClick={() => setDeleting(c)} />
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
    <VStack gap={4} hAlign="center">
      <EmptyState icon={<Icon icon={Sparkles} />} title="Rover AI Assistant"
        description="Ask about deploying, build and runtime errors, domains or your own services. It reads your Rover logs and settings; it never changes anything." />
      <Grid columns={{ minWidth: variant === 'panel' ? 160 : 220 }} gap={2} width="100%">
        {SUGGESTED_PROMPTS.map((p) => (
          <Button key={p} label={p} variant="secondary" onClick={() => void send(p)} isDisabled={!configured} />
        ))}
      </Grid>
    </VStack>
  )

  const chat = (
    <ChatLayout
      density={variant === 'panel' ? 'compact' : 'balanced'}
      emptyState={messages.length || streaming ? undefined : empty}
      composer={
        <ChatComposer value={input} onChange={setInput} onSubmit={(v) => void send(v)}
          placeholder={configured ? 'Ask about a deployment, an error or a framework…' : 'The assistant is not set up yet'}
          isDisabled={!configured} isStopShown={streaming} onStop={() => abort.current?.abort()}
          status={error ? { type: 'error', message: error } : undefined} />
      }>
      {messages.length || streaming ? <ChatMessageList isStreaming={streaming}>
        {messages.map((m) => (
          <AssistantMessageView key={m.id} role={m.role} content={m.content} tools={m.tools} stopped={m.stopped}
            onRegenerate={m.id === lastAssistant?.id && !streaming && configured ? () => void regenerate() : undefined} />
        ))}
        {draft ? (
          <AssistantMessageView role="assistant" content={draft.text} tools={draft.tools} isStreaming status={draft.status} />
        ) : null}
      </ChatMessageList> : null}
    </ChatLayout>
  )

  return (
    <VStack gap={3} height="100%">
      {status.data && !status.data.configured ? (
        <Banner status="warning" title="The AI Assistant is not set up on this installation yet."
          description="The operator needs to set GROQ_API_KEY on the Rover server." />
      ) : null}
      {narrow ? (
        <>
          {sidebar}
          <StackItem size="fill">{chat}</StackItem>
        </>
      ) : (
        <StackItem size="fill">
          <HStack gap={4} height="100%">
            <VStack width="17rem" height="100%">{sidebar}</VStack>
            <StackItem size="fill">{chat}</StackItem>
          </HStack>
        </StackItem>
      )}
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
    </VStack>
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
