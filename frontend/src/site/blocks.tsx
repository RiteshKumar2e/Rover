import { Fragment, useMemo, useState, type ReactNode } from 'react'
import { ArrowDown, ArrowRight, Check, Circle, Minus, type LucideIcon } from 'lucide-react'
import { Badge } from '@astryxdesign/core/Badge'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { Collapsible } from '@astryxdesign/core/Collapsible'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Section } from '@astryxdesign/core/Section'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useIsNarrow } from '../hooks/useIsNarrow'
import { AVAILABILITY_LABEL, type Availability } from './nav'

export const CONTENT_WIDTH = 1120

export function Band({ id, children, tone = 'plain', narrow, grid = false }: {
  id?: string; children: ReactNode; tone?: 'plain' | 'muted'; narrow?: boolean; grid?: boolean
}) {
  const isNarrow = useIsNarrow()
  return (
    <Section variant={tone === 'muted' ? 'muted' : 'transparent'} paddingBlock={isNarrow ? 8 : 10}
      paddingInline={isNarrow ? 4 : 10} dividers={tone === 'muted' ? ['top', 'bottom'] : undefined}
      className={grid ? 'rover-canvas-grid' : undefined}>
      <VStack gap={8} maxWidth={narrow ? 760 : CONTENT_WIDTH} id={id}>{children}</VStack>
    </Section>
  )
}

export function SectionHeading({ eyebrow, title, text }: { eyebrow?: string; title: string; text?: ReactNode }) {
  return (
    <VStack gap={2} maxWidth={680}>
      {eyebrow ? <span className="rover-eyebrow">{eyebrow}</span> : null}
      <Heading level={2} type="display-3" textWrap="balance">{title}</Heading>
      {text ? <Text color="secondary" size="lg" textWrap="pretty">{text}</Text> : null}
    </VStack>
  )
}

export function AvailabilityBadge({ value }: { value: Availability }) {
  const variant = value === 'available' ? 'success' : value === 'partial' ? 'warning' : 'neutral'
  return <Badge label={AVAILABILITY_LABEL[value]} variant={variant} />
}

export function PageHero({ eyebrow, title, lead, availability, actions, aside }: {
  eyebrow?: string; title: string; lead: string; availability?: Availability; actions?: ReactNode; aside?: ReactNode
}) {
  const narrow = useIsNarrow(960)
  const text = (
    <VStack gap={4} maxWidth={680}>
      <HStack gap={2} vAlign="center" wrap="wrap">
        {eyebrow ? <Text type="label" color="accent" weight="semibold">{eyebrow}</Text> : null}
        {availability ? <AvailabilityBadge value={availability} /> : null}
      </HStack>
      <Heading level={1} type="display-2" textWrap="balance">{title}</Heading>
      <Text size="lg" color="secondary" textWrap="pretty">{lead}</Text>
      {actions ? <HStack gap={3} wrap="wrap">{actions}</HStack> : null}
    </VStack>
  )
  return (
    <Band>
      {aside && !narrow ? (
        <Grid columns={2} gap={10} align="center">{text}{aside}</Grid>
      ) : (
        <VStack gap={8}>{text}{aside}</VStack>
      )}
    </Band>
  )
}

export interface FlowNode { icon: LucideIcon; title: string; detail?: string; muted?: boolean }

/** Left-to-right process diagram that stacks vertically on narrow screens. */
export function FlowDiagram({ nodes, label }: { nodes: FlowNode[]; label: string }) {
  const narrow = useIsNarrow(900)
  const Arrow = narrow ? ArrowDown : ArrowRight
  const Stack = narrow ? VStack : HStack
  return (
    <Stack gap={2} align="stretch" aria-label={label} role="list">
      {nodes.map((n, i) => (
        <Fragment key={n.title}>
          <Card padding={4} variant={n.muted ? 'muted' : 'default'} width={narrow ? '100%' : undefined}>
            <VStack gap={2} role="listitem">
              <Icon icon={n.icon} color={n.muted ? 'secondary' : 'accent'} />
              <Text weight="semibold">{n.title}</Text>
              {n.detail ? <Text type="supporting">{n.detail}</Text> : null}
            </VStack>
          </Card>
          {i < nodes.length - 1 ? (
            <VStack hAlign="center" vAlign="center"><Icon icon={Arrow} color="secondary" size="sm" /></VStack>
          ) : null}
        </Fragment>
      ))}
    </Stack>
  )
}

/** Text on one side, a supporting visual on the other. */
export function Split({ title, text, bullets, aside, reverse }: {
  title: string; text?: ReactNode; bullets?: string[]; aside: ReactNode; reverse?: boolean
}) {
  const narrow = useIsNarrow(960)
  const copy = (
    <VStack gap={3}>
      <Heading level={3}>{title}</Heading>
      {text ? <Text color="secondary">{text}</Text> : null}
      {bullets ? <CheckList items={bullets} /> : null}
    </VStack>
  )
  if (narrow) return <VStack gap={5}>{copy}{aside}</VStack>
  return <Grid columns={2} gap={10} align="center">{reverse ? <>{aside}{copy}</> : <>{copy}{aside}</>}</Grid>
}

export function CheckList({ items }: { items: string[] }) {
  return (
    <VStack gap={1.5} role="list">
      {items.map((t) => (
        <HStack key={t} gap={2} vAlign="start" role="listitem">
          <Icon icon={Check} size="sm" color="success" />
          <Text>{t}</Text>
        </HStack>
      ))}
    </VStack>
  )
}

/** Panels showing sample data are always labelled as illustrative. */
export function Illustrative({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rover-preview-window">
      <div className="rover-preview-header">
        <HStack gap={2} vAlign="center">
          <span className="rover-window-dots" aria-hidden="true">
            <span className="rover-window-dot" />
            <span className="rover-window-dot" />
            <span className="rover-window-dot" />
          </span>
          <Text type="code" size="sm" weight="medium">{title}</Text>
        </HStack>
        <Badge label="Illustrative" variant="neutral" />
      </div>
      {children}
    </div>
  )
}

export function Code({ code, language, title }: { code: string; language: string; title?: string }) {
  return <CodeBlock code={code} language={language} title={title} width="100%" isWrapped />
}

export type Cell = string | boolean | null

/** Simple comparison/spec table; booleans render as check / dash. */
export function SpecTable({ columns, rows, label }: { columns: string[]; rows: Cell[][]; label?: string }) {
  type Row = { id: string } & Record<string, unknown>
  const data: Row[] = rows.map((r, i) => ({ id: String(i), ...Object.fromEntries(r.map((c, j) => [`c${j}`, c])) }))
  const render = (v: unknown) => v === true ? <Icon icon={Check} size="sm" color="success" label="Yes" />
    : v === false || v === null ? <Icon icon={Minus} size="sm" color="secondary" label="No" />
      : <Text>{String(v)}</Text>
  return (
    <Card padding={0}>
      <Table<Row> idKey="id" data={data} density="compact" aria-label={label}
        columns={columns.map((c, j) => ({ key: `c${j}`, header: c, renderCell: (r: Row) => j === 0
          ? <Text weight="semibold">{String(r[`c${j}`])}</Text> : render(r[`c${j}`]) }))} />
    </Card>
  )
}

export interface TimelineItem { status: 'done' | 'active' | 'failed' | 'idle'; title: string; detail: string }

export function Timeline({ items }: { items: TimelineItem[] }) {
  const variant = { done: 'success', active: 'accent', failed: 'error', idle: 'neutral' } as const
  return (
    <VStack gap={0} role="list">
      {items.map((it, i) => (
        <HStack key={it.title} gap={3} vAlign="start" role="listitem">
          <VStack hAlign="center" gap={1}>
            <StatusDot variant={variant[it.status]} label={it.status} />
            {i < items.length - 1 ? <Icon icon={Circle} size="xsm" color="disabled" /> : null}
          </VStack>
          <VStack gap={0.5} paddingBlockEnd={3}>
            <Text weight="semibold">{it.title}</Text>
            <Text type="supporting">{it.detail}</Text>
          </VStack>
        </HStack>
      ))}
    </VStack>
  )
}

export function FeatureGrid({ items, columns = 280 }: {
  items: { icon: LucideIcon; title: string; text: string; badge?: string }[]; columns?: number
}) {
  return (
    <Grid columns={{ minWidth: columns }} gap={6}>
      {items.map((f) => (
        <HStack key={f.title} gap={3} vAlign="start">
          <Icon icon={f.icon} color="secondary" />
          <VStack gap={1}>
            <HStack gap={2} vAlign="center" wrap="wrap">
              <Text weight="semibold">{f.title}</Text>
              {f.badge ? <Badge label={f.badge} /> : null}
            </HStack>
            <Text color="secondary">{f.text}</Text>
          </VStack>
        </HStack>
      ))}
    </Grid>
  )
}

export function FAQ({ items }: { items: [string, string][] }) {
  return (
    <VStack gap={2} maxWidth={820}>
      {items.map(([q, a]) => (
        <Card key={q} padding={4}>
          <Collapsible defaultIsOpen={false} trigger={<Text weight="semibold">{q}</Text>}>
            <VStack paddingBlockStart={2}>
              <Text color="secondary">{a}</Text>
            </VStack>
          </Collapsible>
        </Card>
      ))}
    </VStack>
  )
}

export function CTABand({ title, text, primary = { label: 'Start building', href: '/register' },
  secondary }: { title: string; text?: string; primary?: { label: string; href: string };
  secondary?: { label: string; href: string } }) {
  return (
    <Band tone="muted">
      <Card padding={8}>
        <HStack gap={6} hAlign="between" vAlign="center" wrap="wrap">
          <VStack gap={2} maxWidth={600}>
            <Heading level={2} type="display-3">{title}</Heading>
            {text ? <Text color="secondary" size="lg">{text}</Text> : null}
          </VStack>
          <HStack gap={3} wrap="wrap">
            <Button label={primary.label} variant="primary" size="lg" href={primary.href} />
            {secondary ? <Button label={secondary.label} size="lg" variant="secondary" href={secondary.href} /> : null}
          </HStack>
        </HStack>
      </Card>
    </Band>
  )
}

/* ---- cron expression explainer (real parser for the 5-field format) ------------------- */
const FIELDS = [
  { name: 'minute', min: 0, max: 59 }, { name: 'hour', min: 0, max: 23 }, { name: 'day of month', min: 1, max: 31 },
  { name: 'month', min: 1, max: 12 }, { name: 'day of week', min: 0, max: 6 },
]
const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

function describeField(raw: string, f: (typeof FIELDS)[number]): string {
  if (raw === '*') return `every ${f.name}`
  const step = raw.match(/^\*\/(\d+)$/)
  if (step) return `every ${step[1]} ${f.name}s`
  const parts = raw.split(',')
  for (const p of parts) {
    const m = p.match(/^(\d+)(?:-(\d+))?$/)
    if (!m) throw new Error(`“${raw}” is not supported in the ${f.name} field`)
    for (const n of [m[1], m[2]].filter(Boolean).map(Number)) {
      if (n < f.min || n > f.max) throw new Error(`${f.name} must be between ${f.min} and ${f.max}`)
    }
  }
  const fmt = (v: string) => f.name === 'day of week' ? v.split('-').map((d) => DAYS[Number(d)]).join(' to ') : v
  return `${f.name} ${parts.map(fmt).join(', ')}`
}

export function describeCron(expr: string): string {
  const parts = expr.trim().split(/\s+/)
  if (parts.length !== 5) throw new Error('Use 5 fields: minute hour day-of-month month day-of-week')
  const descs = parts.map((p, i) => describeField(p, FIELDS[i])) // validates every field
  const [mi, h, dom, mon, dow] = parts
  const out: string[] = []
  if (/^\d+$/.test(mi) && /^\d+$/.test(h)) out.push(`At ${h.padStart(2, '0')}:${mi.padStart(2, '0')} UTC`)
  else out.push(`${descs[0]}, ${descs[1]} (UTC)`.replace(/^every minute, every hour/, 'Every minute'))
  if (dom !== '*') out.push(`on ${descs[2]}`)
  if (mon !== '*') out.push(`in ${descs[3]}`)
  if (dow !== '*') out.push(`on ${descs[4].replace('day of week ', '')}`)
  if (dom === '*' && dow === '*' && /^\d+$/.test(h)) out.push('every day')
  return out.join(', ')
}

export function CronExplainer() {
  const [expr, setExpr] = useState('30 2 * * 1-5')
  const result = useMemo(() => {
    try {
      return { ok: true, text: describeCron(expr) }
    } catch (e) {
      return { ok: false, text: (e as Error).message }
    }
  }, [expr])
  return (
    <Card>
      <VStack gap={3}>
        <TextInput label="Cron expression" value={expr} onChange={setExpr} width="100%"
          description="Five fields: minute, hour, day of month, month, day of week"
          status={result.ok ? undefined : { type: 'error', message: result.text }} />
        {result.ok ? <Text aria-live="polite"><Text weight="semibold">Runs:</Text> {result.text}</Text> : null}
        <HStack gap={2} wrap="wrap">
          {['*/15 * * * *', '0 * * * *', '0 3 * * *', '30 2 * * 1-5', '0 9 1 * *'].map((x) => (
            <Button key={x} label={x} size="sm" variant="ghost" onClick={() => setExpr(x)} />
          ))}
        </HStack>
      </VStack>
    </Card>
  )
}
