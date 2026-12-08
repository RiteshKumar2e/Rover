import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { poll } from '../../services/polling'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronUp, Copy, Download, Eraser, Maximize2, Minimize2, Pause, Play } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Selector } from '@astryxdesign/core/Selector'
import { Spinner } from '@astryxdesign/core/Spinner'
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl'
import { Switch } from '@astryxdesign/core/Switch'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { DeployStatusLabel, StatusLabel } from '../../components/Status'
import { downloadUrl, get, post, wsUrl } from '../../services/api'
import { duration, shortSha } from '../../services/format'
import type { Deployment, LogLine } from '../../types/api'
import { DeploymentFailure } from '../service/DeploymentFailure'

type Stream = 'build' | 'deploy' | 'runtime'
type StreamState = 'loading' | 'live' | 'reconnecting' | 'error'

const MAX_LINES = 5000
const BACKOFF = [1000, 2000, 4000, 8000, 15000]

/**
 * Initial page over REST, then new lines over a WebSocket. The database is the source of truth:
 * on any disconnect the hook reconnects with the last line id it holds as the cursor, and only
 * appends ids above it, so a reconnect never duplicates or loses lines.
 */
export function useLogStream(serviceId: string, stream: Stream, deploymentId: string | null) {
  const [lines, setLines] = useState<LogLine[]>([])
  const [state, setState] = useState<StreamState>('loading')
  const [attempt, setAttempt] = useState(0)
  const lastId = useRef(0)

  useEffect(() => {
    let cancelled = false
    let socket: WebSocket | null = null
    let retry: number | undefined
    let failures = 0
    lastId.current = 0
    setLines([])
    setState('loading')
    const dep = deploymentId ? `&deployment_id=${deploymentId}` : ''

    const append = (incoming: LogLine[]) => {
      const fresh = incoming.filter((l) => l.id > lastId.current)
      if (!fresh.length) return
      lastId.current = fresh[fresh.length - 1].id
      setLines((prev) => [...prev, ...fresh].slice(-MAX_LINES))
    }

    const connect = () => {
      if (cancelled) return
      socket = new WebSocket(wsUrl(`/api/services/${serviceId}/logs/ws?stream=${stream}${dep}&after_id=${lastId.current}`))
      socket.onopen = () => { if (!cancelled) { failures = 0; setState('live') } }
      socket.onmessage = (ev) => {
        const msg = JSON.parse(ev.data as string) as { type: string; lines: LogLine[] }
        if (msg.type === 'lines') append(msg.lines)
      }
      socket.onclose = (ev) => {
        if (cancelled) return
        // 4401/4403/4422: not allowed or bad request. Retrying won't help.
        if (ev.code >= 4400 && ev.code < 4500) { setState('error'); return }
        setState('reconnecting')
        retry = window.setTimeout(connect, BACKOFF[Math.min(failures++, BACKOFF.length - 1)])
      }
    }

    get<LogLine[]>(`/api/services/${serviceId}/logs?stream=${stream}${dep}&limit=1000`)
      .then((initial) => { if (!cancelled) { append(initial); connect() } })
      .catch(() => !cancelled && setState('error'))
    return () => {
      cancelled = true
      window.clearTimeout(retry)
      socket?.close()
    }
  }, [serviceId, stream, deploymentId, attempt])

  return { lines, state, reconnect: () => setAttempt((n) => n + 1) }
}

function highlight(text: string, needle: string): ReactNode {
  if (!needle) return text
  const lower = text.toLowerCase()
  const parts: ReactNode[] = []
  let from = 0
  for (let i = lower.indexOf(needle); i !== -1; i = lower.indexOf(needle, from)) {
    parts.push(text.slice(from, i), <mark key={i}>{text.slice(i, i + needle.length)}</mark>)
    from = i + needle.length
  }
  parts.push(text.slice(from))
  return parts.map((p, i) => <Fragment key={i}>{p}</Fragment>)
}

const LEVEL_LABEL: Record<string, string> = { info: 'INFO', warn: 'WARN', error: 'ERROR' }

function LogRow({ line, needle }: { line: LogLine; needle: string }) {
  // "==>" lines are written by Rover itself; everything else is the process's own output.
  const platform = line.message.startsWith('==>')
  return (
    <li className="logx__row" data-level={line.level} data-platform={platform || undefined}>
      <time dateTime={line.ts}>{new Date(line.ts).toLocaleTimeString([], { hour12: false })}</time>
      <span className="logx__lv">{LEVEL_LABEL[line.level] ?? line.level.toUpperCase()}</span>
      <span className="logx__msg">{highlight(line.message, needle)}</span>
    </li>
  )
}

const RANGES = [
  { value: 'all', label: 'All time', ms: 0 },
  { value: '15m', label: 'Last 15 minutes', ms: 15 * 60_000 },
  { value: '1h', label: 'Last hour', ms: 60 * 60_000 },
  { value: '24h', label: 'Last 24 hours', ms: 24 * 60 * 60_000 },
]

const EMPTY_TEXT: Record<Stream, string> = {
  build: 'Clone, detection and build output appear here as soon as a worker starts this deployment.',
  deploy: 'Container start, port and health-check output appear here once the build finishes.',
  runtime: 'Your app’s stdout and stderr appear here while the service is running.',
}

function LogPanel({ serviceId, stream, deploymentId, deployment }: {
  serviceId: string; stream: Stream; deploymentId: string | null; deployment?: Deployment
}) {
  const { lines, state, reconnect } = useLogStream(serviceId, stream, deploymentId)
  const [q, setQ] = useState('')
  const [level, setLevel] = useState<string>('all')
  const [range, setRange] = useState('all')
  const [follow, setFollow] = useState(true)
  // Pausing freezes what you see; new lines keep arriving in the background.
  const [pausedAt, setPausedAt] = useState<number | null>(null)
  // Clear hides what is on screen (by line id). Nothing is deleted; Download still has everything.
  const [clearedAfter, setClearedAfter] = useState(0)
  const [copied, setCopied] = useState(false)
  const [full, setFull] = useState(false)
  const [match, setMatch] = useState(-1)
  const box = useRef<HTMLDivElement>(null)

  const visible = pausedAt === null ? lines : lines.slice(0, pausedAt)
  const shown = clearedAfter ? visible.filter((l) => l.id > clearedAfter) : visible
  const pending = pausedAt === null ? 0 : lines.length - pausedAt
  const needle = q.trim().toLowerCase()
  const filtered = useMemo(() => {
    const ms = RANGES.find((r) => r.value === range)?.ms ?? 0
    // eslint-disable-next-line react-hooks/purity -- the time window is relative to when filters change
    const since = ms ? Date.now() - ms : 0
    return shown.filter((l) => (level === 'all' || l.level === level)
      && (!needle || l.message.toLowerCase().includes(needle))
      && (!since || new Date(l.ts).getTime() >= since))
  }, [shown, needle, level, range])

  useEffect(() => {
    if (follow && pausedAt === null && !needle && box.current) box.current.scrollTop = box.current.scrollHeight
  }, [filtered, follow, pausedAt, needle])

  // Escape leaves fullscreen.
  useEffect(() => {
    if (!full) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setFull(false) }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [full])

  const goToMatch = useCallback((dir: 1 | -1) => {
    const marks = box.current?.querySelectorAll('mark')
    if (!marks?.length) return
    const next = (match + dir + marks.length) % marks.length
    marks.forEach((m, i) => m.classList.toggle('is-current', i === next))
    marks[next].scrollIntoView?.({ block: 'center' })
    setMatch(next)
  }, [match])
  const matchCount = needle ? filtered.reduce((n, l) => n + l.message.toLowerCase().split(needle).length - 1, 0) : 0

  const asText = () => filtered.map((l) => `${l.ts} [${l.level.toUpperCase()}] ${l.message}`).join('\n')
  const dep = deploymentId ? `&deployment_id=${deploymentId}` : ''
  const live = state === 'live'
  // "Streaming logs", not "Live": during a deploy "Live" read as if the app were already live.
  const statusLabel = pausedAt !== null ? 'Paused' : live ? 'Streaming logs' : state === 'reconnecting' ? 'Reconnecting…'
    : state === 'loading' ? 'Connecting' : 'Not streaming'
  const finished = !!deployment && !['queued', 'preparing', 'building', 'deploying'].includes(deployment.status)

  return (
    <section className={`logx${full ? ' logx--full' : ''}`} aria-label={`${stream} logs`}>
      <VStack gap={3}>
        <HStack gap={2} wrap="wrap" vAlign="center" hAlign="between">
          <HStack gap={2} wrap="wrap" vAlign="center">
            <TextInput label="Search logs" isLabelHidden placeholder="Search logs" value={q}
              onChange={(v) => { setQ(v); setMatch(-1) }}
              startIcon="search" size="sm" width={220} hasClear />
            {needle ? (
              <HStack gap={0.5} vAlign="center">
                <Text type="supporting" hasTabularNumbers>
                  {!matchCount ? 'No matches' : match < 0 ? `${matchCount} match${matchCount === 1 ? '' : 'es'}` : `${match + 1}/${matchCount}`}
                </Text>
                <IconButton label="Previous match" size="sm" variant="ghost" icon={<Icon icon={ChevronUp} />}
                  isDisabled={!matchCount} onClick={() => goToMatch(-1)} />
                <IconButton label="Next match" size="sm" variant="ghost" icon={<Icon icon={ChevronDown} />}
                  isDisabled={!matchCount} onClick={() => goToMatch(1)} />
              </HStack>
            ) : null}
            <Selector label="Severity" isLabelHidden size="sm" width={140} value={level}
              onChange={(v) => setLevel(v ?? 'all')}
              options={[{ value: 'all', label: 'All levels' }, { value: 'error', label: 'Errors' },
                { value: 'warn', label: 'Warnings' }, { value: 'info', label: 'Info' }]} />
            <Selector label="Time range" isLabelHidden size="sm" width={170} value={range}
              onChange={(v) => setRange(v ?? 'all')} options={RANGES.map(({ value, label }) => ({ value, label }))} />
          </HStack>
          <HStack gap={2} wrap="wrap" vAlign="center">
            <Button size="sm" label={pausedAt === null ? 'Pause' : pending ? `Resume (${pending} new)` : 'Resume'}
              icon={<Icon icon={pausedAt === null ? Pause : Play} />} isDisabled={!live && pausedAt === null}
              onClick={() => setPausedAt(pausedAt === null ? lines.length : null)} />
            <Switch label="Follow" value={follow} onChange={setFollow} size="sm" />
            <Button label={copied ? 'Copied' : 'Copy'} size="sm" icon={<Icon icon={Copy} />} isDisabled={!filtered.length}
              clickAction={async () => {
                await navigator.clipboard.writeText(asText())
                setCopied(true)
                setTimeout(() => setCopied(false), 1500)
              }} />
            <Button label="Download" size="sm" icon={<Icon icon={Download} />}
              href={downloadUrl(`/api/services/${serviceId}/logs/download?stream=${stream}${dep}`)} />
            <IconButton label="Clear view (logs are kept)" tooltip="Clear view (logs are kept)" size="sm" variant="ghost"
              icon={<Icon icon={Eraser} />} isDisabled={!shown.length}
              onClick={() => setClearedAfter(lines[lines.length - 1]?.id ?? 0)} />
            <IconButton label={full ? 'Exit fullscreen' : 'Fullscreen'} tooltip={full ? 'Exit fullscreen (Esc)' : 'Fullscreen'}
              size="sm" variant="ghost" icon={<Icon icon={full ? Minimize2 : Maximize2} />} onClick={() => setFull((f) => !f)} />
          </HStack>
        </HStack>
        {state === 'error' ? (
          <Banner status="error" title="Could not load logs" endContent={<Button label="Retry" size="sm" onClick={reconnect} />} />
        ) : null}
        <div className="logx__box" ref={box} tabIndex={0} role="region" aria-label="Log output" aria-live="off">
          {filtered.length === 0 ? (
            <EmptyState isCompact
              title={shown.length ? 'No lines match your filters' : clearedAfter ? 'View cleared' : state === 'loading' ? 'Loading logs…' : 'No log lines yet'}
              description={shown.length ? undefined : clearedAfter ? 'New lines will appear here. Download still has the full log.'
                : deployment?.failure_stage === 'handoff' && stream === 'build'
                  ? 'No build output: a worker never started this deployment. See the Deploy tab and the failure details above.'
                  : finished && stream !== 'runtime' ? 'This deployment produced no output on this stream.' : EMPTY_TEXT[stream]} />
          ) : (
            <ol className="logx__lines">{filtered.map((l) => <LogRow key={l.id} line={l} needle={needle} />)}</ol>
          )}
        </div>
        <HStack gap={3} hAlign="between" wrap="wrap">
          {deployment && !finished ? (
            <HStack gap={2} vAlign="center">
              <Spinner size="sm" label={`Deployment ${deployment.status}`} />
              <Text type="supporting">{PHASE_TEXT[deployment.status] ?? 'Working…'}</Text>
            </HStack>
          ) : null}
          <Text type="supporting" hasTabularNumbers>
            {filtered.length === shown.length ? `${shown.length} lines` : `${filtered.length} of ${shown.length} lines`}
            {lines.length >= MAX_LINES ? ` (showing the latest ${MAX_LINES}; Download has everything)` : ''}
          </Text>
          <StatusLabel variant={pausedAt !== null || state === 'reconnecting' ? 'warning' : live ? 'success' : state === 'loading' ? 'neutral' : 'error'}
            label={statusLabel} />
        </HStack>
      </VStack>
    </section>
  )
}

const PHASE_TEXT: Record<string, string> = {
  queued: 'Waiting for a build worker…', preparing: 'Cloning and detecting…', building: 'Building the image…',
  deploying: 'Starting and health-checking…',
}

const STREAMS: { value: Stream; label: string }[] = [
  { value: 'build', label: 'Build' }, { value: 'deploy', label: 'Deploy' }, { value: 'runtime', label: 'Runtime' },
]

/** What the selected deployment actually did, from its record: status, timing and any failure. */
function DeploymentHeader({ d, serviceId, onStream }: { d: Deployment; serviceId: string; onStream: (s: Stream) => void }) {
  const qc = useQueryClient()
  const redeploy = useMutation({
    mutationFn: () => post(`/api/deploys/${d.id}/redeploy`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['deploys', serviceId] }),
  })
  return (
    <VStack gap={3}>
      <HStack gap={4} wrap="wrap" vAlign="center">
        <DeployStatusLabel status={d.status} />
        <Text type="code">{shortSha(d.commit_sha)} · {d.branch}</Text>
        <Text type="supporting">Queued <Timestamp value={d.created_at} format="relative" /></Text>
        <Text type="supporting" hasTabularNumbers>
          {d.failure_stage === 'handoff' ? 'Build did not start' : d.started_at ? `Duration ${duration(d.started_at, d.completed_at)}` : 'Waiting for a worker'}
        </Text>
      </HStack>
      <DeploymentFailure deployment={d} isRetrying={redeploy.isPending}
        onRetry={() => redeploy.mutate()}
        onLogs={d.failure_stage === 'handoff' || d.failure_stage === 'deploy' ? () => onStream('deploy') : () => onStream('build')} />
      {redeploy.isError ? <Banner status="error" title={(redeploy.error as Error).message} /> : null}
    </VStack>
  )
}

export function LogViewer({ serviceId, initialStream = 'build', initialDeploymentId = null }: {
  serviceId: string; initialStream?: Stream; initialDeploymentId?: string | null
}) {
  const [stream, setStream] = useState<Stream>(initialStream)
  const deploys = useQuery({ queryKey: ['deploys', serviceId], refetchInterval: poll(5000),
    queryFn: () => get<Deployment[]>(`/api/services/${serviceId}/deploys?limit=30`) })
  const [depId, setDepId] = useState<string | null>(initialDeploymentId)
  const selected = depId ?? deploys.data?.[0]?.id ?? null
  const deployment = deploys.data?.find((d) => d.id === selected)
  const perDeploy = stream !== 'runtime'

  return (
    <VStack gap={4}>
      <HStack gap={3} hAlign="between" wrap="wrap" vAlign="center">
        <SegmentedControl label="Log stream" value={stream} onChange={(v) => setStream(v as Stream)} size="sm">
          {STREAMS.map((s) => <SegmentedControlItem key={s.value} value={s.value} label={s.label} />)}
        </SegmentedControl>
        {perDeploy && deploys.data?.length ? (
          <Selector label="Deployment" isLabelHidden size="sm" width={320} value={selected ?? undefined}
            onChange={(v) => setDepId(v)}
            options={deploys.data.map((d) => ({
              value: d.id,
              label: `${shortSha(d.commit_sha)} · ${d.commit_message?.slice(0, 40) ?? d.id.slice(0, 8)}`,
              description: d.failure_stage ? `${d.status} at ${d.failure_stage}` : d.status,
            }))} />
        ) : null}
      </HStack>
      {perDeploy && deployment ? <DeploymentHeader d={deployment} serviceId={serviceId} onStream={setStream} /> : null}
      {perDeploy && !selected ? (
        <EmptyState isCompact title="No deployments yet" description="Build and deploy logs appear once you deploy." />
      ) : (
        <LogPanel key={`${stream}-${perDeploy ? selected : 'runtime'}`} serviceId={serviceId} stream={stream}
          deploymentId={perDeploy ? selected : null} deployment={perDeploy ? deployment : undefined} />
      )}
    </VStack>
  )
}
