import { useMemo, useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { BreadcrumbItem, Breadcrumbs } from '@astryxdesign/core/Breadcrumbs'
import { Button } from '@astryxdesign/core/Button'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { Divider } from '@astryxdesign/core/Divider'
import { StackItem } from '@astryxdesign/core/Stack'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { Section } from '@astryxdesign/core/Section'
import { Selector } from '@astryxdesign/core/Selector'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { usePageMeta } from '../../hooks/usePageMeta'
import { DOC_CATEGORIES, DOCS, docBySlug, type DocBlock, type DocPage } from '../../site/docs'

const anchor = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

function blockText(b: DocBlock): string {
  if ('p' in b) return b.p
  if ('h' in b) return b.h
  if ('note' in b) return b.note
  if ('code' in b) return b.code
  if ('list' in b) return b.list.join(' ')
  return b.steps.join(' ')
}

/** Ranked search over titles, summaries and body text. */
export function searchDocs(q: string): DocPage[] {
  const terms = q.toLowerCase().split(/\s+/).filter(Boolean)
  if (!terms.length) return []
  return DOCS.map((d) => {
    const title = d.title.toLowerCase()
    const body = (d.summary + ' ' + d.body.map(blockText).join(' ')).toLowerCase()
    let score = 0
    for (const t of terms) {
      if (title.includes(t)) score += 5
      else if (body.includes(t)) score += 1
      else return { d, score: 0 }
    }
    return { d, score }
  }).filter((r) => r.score > 0).sort((a, b) => b.score - a.score).map((r) => r.d)
}

function Sidebar({ current }: { current?: string }) {
  return (
    <VStack gap={4} role="navigation" aria-label="Documentation">
      {DOC_CATEGORIES.map((cat) => (
        <VStack key={cat} gap={1}>
          <Text type="label" weight="semibold" color="secondary">{cat}</Text>
          {DOCS.filter((d) => d.category === cat).map((d) => (
            <Link key={d.slug} href={`/docs/${d.slug}`} color={d.slug === current ? 'accent' : 'primary'}
              weight={d.slug === current ? 'semibold' : undefined}>{d.title}</Link>
          ))}
        </VStack>
      ))}
    </VStack>
  )
}

function DocSearch() {
  const [q, setQ] = useState('')
  const results = useMemo(() => searchDocs(q), [q])
  return (
    <VStack gap={2}>
      <TextInput label="Search documentation" isLabelHidden placeholder="Search the docs" startIcon="search"
        value={q} onChange={setQ} hasClear width="100%" />
      {q.trim() ? (
        results.length ? (
          <List density="compact" hasDividers aria-label="Search results">
            {results.slice(0, 8).map((d) => (
              <ListItem key={d.slug} label={d.title} description={d.summary} href={`/docs/${d.slug}`} />
            ))}
          </List>
        ) : <Text type="supporting">No pages match “{q}”.</Text>
      ) : null}
    </VStack>
  )
}

function Block({ b }: { b: DocBlock }) {
  if ('h' in b) return <Heading level={2} id={anchor(b.h)}>{b.h}</Heading>
  if ('p' in b) return <Text as="p">{b.p}</Text>
  if ('note' in b) return <Banner status={b.tone === 'warning' ? 'warning' : 'info'} title={b.note} />
  if ('code' in b) return <CodeBlock code={b.code} language={b.lang} title={b.title} width="100%" isWrapped />
  const ordered = 'steps' in b
  const items = ordered ? b.steps : b.list
  return (
    <VStack gap={1.5} as={ordered ? 'ol' : 'ul'}>
      {items.map((it, i) => (
        <HStack key={it} gap={2} vAlign="start" as="li">
          <Text color="secondary" hasTabularNumbers>{ordered ? `${i + 1}.` : '•'}</Text>
          <Text>{it}</Text>
        </HStack>
      ))}
    </VStack>
  )
}

function Layout({ current, children, toc }: { current?: string; children: React.ReactNode; toc?: React.ReactNode }) {
  const narrow = useIsNarrow(1024)
  const navigate = useNavigate()
  return (
    <Section variant="transparent" paddingBlock={8} paddingInline={narrow ? 4 : 8}>
      {narrow ? (
        <VStack gap={6}>
          <VStack gap={3}>
            <DocSearch />
            <Selector label="Documentation page" value={current} placeholder="Browse all pages" width="100%"
              options={DOC_CATEGORIES.map((c) => ({ type: 'section' as const, label: c,
                options: DOCS.filter((d) => d.category === c).map((d) => ({ value: d.slug, label: d.title })) }))}
              onChange={(v) => v && navigate(`/docs/${v}`)} />
          </VStack>
          {children}
        </VStack>
      ) : (
        <HStack gap={10} vAlign="start">
          <StackItem size="static"><VStack gap={5} width={240}><DocSearch /><Sidebar current={current} /></VStack></StackItem>
          <StackItem size="fill"><VStack maxWidth={780}>{children}</VStack></StackItem>
          {toc ? <StackItem size="static"><VStack width={200}>{toc}</VStack></StackItem> : null}
        </HStack>
      )}
    </Section>
  )
}

export function DocsIndexPage() {
  usePageMeta('Documentation', 'Rover documentation: deploy web services and static sites, configure builds, environment variables, domains, logs and troubleshooting.')
  return (
    <Layout>
      <VStack gap={6}>
        <VStack gap={2}>
          <Heading level={1}>Documentation</Heading>
          <Text color="secondary" size="lg">Everything you need to deploy and run services on Rover.</Text>
          <HStack gap={2} wrap="wrap">
            <Button label="Deploy your first app" variant="primary" href="/docs/getting-started" />
            <Button label="API reference" variant="ghost" href="/api/docs" />
          </HStack>
        </VStack>
        {DOC_CATEGORIES.map((cat) => (
          <VStack key={cat} gap={2}>
            <Heading level={2}>{cat}</Heading>
            <List density="compact" hasDividers>
              {DOCS.filter((d) => d.category === cat).map((d) => (
                <ListItem key={d.slug} label={d.title} description={d.summary} href={`/docs/${d.slug}`} />
              ))}
            </List>
          </VStack>
        ))}
      </VStack>
    </Layout>
  )
}

export function DocPageView() {
  const { slug = '' } = useParams()
  const doc = docBySlug(slug)
  usePageMeta(doc ? `${doc.title} · Docs` : 'Docs', doc?.summary)
  if (!doc) return <Navigate to="/docs" replace />
  const i = DOCS.indexOf(doc)
  const prev = DOCS[i - 1]
  const next = DOCS[i + 1]
  const headings = doc.body.filter((b): b is { h: string } => 'h' in b)
  const toc = headings.length ? (
    <VStack gap={1} role="navigation" aria-label="On this page">
      <Text type="label" weight="semibold" color="secondary">On this page</Text>
      {headings.map((h) => <Link key={h.h} href={`#${anchor(h.h)}`} color="secondary">{h.h}</Link>)}
    </VStack>
  ) : undefined
  return (
    <Layout current={doc.slug} toc={toc}>
      <VStack gap={4}>
        <Breadcrumbs variant="supporting">
          <BreadcrumbItem href="/docs">Docs</BreadcrumbItem>
          <BreadcrumbItem>{doc.category}</BreadcrumbItem>
          <BreadcrumbItem isCurrent>{doc.title}</BreadcrumbItem>
        </Breadcrumbs>
        <VStack gap={1}>
          <Heading level={1}>{doc.title}</Heading>
          <Text color="secondary" size="lg">{doc.summary}</Text>
        </VStack>
        {doc.body.map((b, k) => <Block key={k} b={b} />)}
        <Divider />
        <HStack hAlign="between" gap={3} wrap="wrap">
          {prev ? <Button label={prev.title} variant="ghost" href={`/docs/${prev.slug}`} icon={<Icon icon={ArrowLeft} />} /> : <Text> </Text>}
          {next ? <Button label={next.title} variant="ghost" href={`/docs/${next.slug}`} endContent={<Icon icon={ArrowRight} />} /> : null}
        </HStack>
      </VStack>
    </Layout>
  )
}
