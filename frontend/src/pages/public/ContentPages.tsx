import { useMemo, useState } from 'react'
import { Navigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { BreadcrumbItem, Breadcrumbs } from '@astryxdesign/core/Breadcrumbs'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { Selector } from '@astryxdesign/core/Selector'
import { Text } from '@astryxdesign/core/Text'
import { TextArea } from '@astryxdesign/core/TextArea'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { VisuallyHidden } from '@astryxdesign/core/VisuallyHidden'
import { Form } from '../../components/Form'
import { TURNSTILE_SITE_KEY, Turnstile } from '../../features/auth/Turnstile'
import { CONTACT_EMAIL } from '../../features/legal'
import { usePageMeta } from '../../hooks/usePageMeta'
import { ApiError, post } from '../../services/api'
import { Band, CTABand, Code, PageHero, SpecTable } from '../../site/blocks'
import { CHANGELOG, POSTS, changelogBySlug } from '../../site/changelog'
import { DOCS } from '../../site/docs'
import { TEMPLATES, templateBySlug, type Template } from '../../site/templates'

/* ---- Contact ------------------------------------------------------------------------------------- */
const TOPICS = [
  { value: 'sales', label: 'Plans and pricing' }, { value: 'support', label: 'Help with a deploy' },
  { value: 'security', label: 'Security report' }, { value: 'feedback', label: 'Product feedback' },
  { value: 'other', label: 'Something else' },
]

export function ContactPage() {
  usePageMeta('Contact', 'Contact the Rover team about plans, support, security reports or feedback.')
  const [params] = useSearchParams()
  const [form, setForm] = useState({ name: '', email: '', topic: params.get('topic') ?? 'support', message: '', website: '' })
  const [captcha, setCaptcha] = useState<string | null>(null)
  const [captchaReset, setCaptchaReset] = useState(0)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const send = useMutation({
    mutationFn: () => post('/api/contact', { ...form, captcha_token: captcha }),
    onError: () => setCaptchaReset((k) => k + 1), // the token was used; get a fresh one for the retry
  })
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }))
  const submit = () => {
    const e: Record<string, string> = {}
    if (!form.name.trim()) e.name = 'Enter your name'
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) e.email = 'Enter a valid email address'
    if (form.message.trim().length < 10) e.message = 'Write at least 10 characters'
    setErrors(e)
    if (!Object.keys(e).length) send.mutate()
  }
  const status = (k: string) => (errors[k] ? { type: 'error' as const, message: errors[k] } : undefined)
  return (
    <Band narrow>
      <VStack gap={2}>
        <Heading level={1}>Contact</Heading>
        <Text color="secondary" size="lg">Questions about plans, a deploy that won’t start, or a security report. Messages go to the Rover team.</Text>
        {CONTACT_EMAIL ? <Text color="secondary">Prefer email? <Link href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</Link></Text> : null}
      </VStack>
      {send.isSuccess ? (
        <Banner status="success" title="Message received" description="Thanks. We’ve stored your message and will reply by email." />
      ) : (
        <Card>
          <Form onSubmit={submit}>
            {send.error ? <Banner status="error" title={send.error instanceof ApiError ? send.error.message : 'Could not send your message'} /> : null}
            <TextInput label="Name" htmlName="name" value={form.name} onChange={set('name')} autoComplete="name" width="100%" isRequired status={status('name')} />
            <TextInput label="Email" htmlName="email" type="email" value={form.email} onChange={set('email')} autoComplete="email" width="100%" isRequired status={status('email')} />
            <Selector label="Topic" htmlName="topic" value={form.topic} options={TOPICS} onChange={(v) => set('topic')(v ?? 'other')} width="100%" />
            <TextArea label="Message" htmlName="message" value={form.message} onChange={set('message')} rows={6} maxLength={5000} width="100%" isRequired status={status('message')} />
            <VisuallyHidden><label aria-hidden="true">Website<input type="text" name="website" tabIndex={-1} autoComplete="off" value={form.website} onChange={(e) => set('website')(e.target.value)} /></label></VisuallyHidden>
            <Turnstile onToken={setCaptcha} action="contact" resetKey={captchaReset} />
            <HStack><Button type="submit" label="Send message" variant="primary" isLoading={send.isPending} isDisabled={!!TURNSTILE_SITE_KEY && !captcha} /></HStack>
          </Form>
        </Card>
      )}
    </Band>
  )
}

/* ---- Blog ---------------------------------------------------------------------------------------- */
export function BlogPage() {
  usePageMeta('Blog', 'Engineering notes and announcements from the Rover team.')
  return (
    <Band narrow>
      <VStack gap={2}><Heading level={1}>Blog</Heading><Text color="secondary" size="lg">Engineering notes and announcements.</Text></VStack>
      {POSTS.length === 0 ? (
        <EmptyState title="No posts published yet" description="The first articles are being written. Product changes are already listed in the changelog."
          actions={<Button label="Read the changelog" href="/changelog" />} />
      ) : null}
    </Band>
  )
}

export function BlogPostPage() {
  return <Navigate to="/blog" replace />
}

/* ---- Changelog ------------------------------------------------------------------------------------ */
export function ChangelogPage() {
  usePageMeta('Changelog', 'Every Rover release with dates, versions and what changed.')
  return (
    <Band narrow>
      <VStack gap={2}><Heading level={1}>Changelog</Heading><Text color="secondary" size="lg">What changed in Rover, newest first.</Text></VStack>
      <VStack gap={6}>
        {CHANGELOG.map((e) => (
          <Card key={e.slug}>
            <VStack gap={2}>
              <HStack gap={2} vAlign="center" wrap="wrap"><Badge label={e.version} /><Text type="supporting">{e.date}</Text>
                {e.tags.map((t) => <Badge key={t} label={t} variant="info" />)}</HStack>
              <Link href={`/changelog/${e.slug}`} weight="semibold">{e.title}</Link>
              <Text color="secondary">{e.summary}</Text>
            </VStack>
          </Card>
        ))}
      </VStack>
    </Band>
  )
}

export function ChangelogEntryPage() {
  const { slug = '' } = useParams()
  const e = changelogBySlug(slug)
  usePageMeta(e ? `${e.title} · Changelog` : 'Changelog', e?.summary)
  if (!e) return <Navigate to="/changelog" replace />
  return (
    <Band narrow>
      <Breadcrumbs variant="supporting"><BreadcrumbItem href="/changelog">Changelog</BreadcrumbItem><BreadcrumbItem isCurrent>{e.version}</BreadcrumbItem></Breadcrumbs>
      <VStack gap={2}>
        <HStack gap={2}><Badge label={e.version} /><Text type="supporting">{e.date}</Text></HStack>
        <Heading level={1}>{e.title}</Heading>
        <Text color="secondary" size="lg">{e.summary}</Text>
      </VStack>
      {e.sections.map((s) => (
        <VStack key={s.title} gap={2}>
          <Heading level={2}>{s.title}</Heading>
          <VStack gap={1} as="ul">{s.items.map((i) => <HStack key={i} gap={2} as="li"><Text color="secondary">•</Text><Text>{i}</Text></HStack>)}</VStack>
        </VStack>
      ))}
    </Band>
  )
}

/* ---- Quickstarts ------------------------------------------------------------------------------------ */
export function QuickstartsPage() {
  usePageMeta('Quickstarts', 'Step-by-step guides to deploy Node.js, React, Next.js, FastAPI, Flask, Django, Go and Docker apps on Rover.')
  const guides = DOCS.filter((d) => d.category === 'Framework guides' || d.slug === 'getting-started' || d.slug === 'docker')
  return (
    <>
      <PageHero eyebrow="Quickstarts" title="From an empty repository to a URL" lead="Pick your stack. Each guide lists the exact settings Rover needs." />
      <Band tone="muted">
        <Grid columns={{ minWidth: 280 }} gap={4}>
          {guides.map((d) => (
            <Card key={d.slug}><VStack gap={1}><Link href={`/docs/${d.slug}`} weight="semibold">{d.title}</Link><Text type="supporting">{d.summary}</Text></VStack></Card>
          ))}
        </Grid>
      </Band>
      <CTABand title="Prefer a working starting point?" primary={{ label: 'Browse templates', href: '/templates' }} />
    </>
  )
}

/* ---- Templates --------------------------------------------------------------------------------------- */
const CATEGORIES = ['All', ...Array.from(new Set(TEMPLATES.map((t) => t.category)))]
const RUNTIMES = ['All', ...Array.from(new Set(TEMPLATES.map((t) => t.runtime)))]

export function filterTemplates(q: string, category: string, runtime: string): Template[] {
  const needle = q.trim().toLowerCase()
  return TEMPLATES.filter((t) => (category === 'All' || t.category === category) && (runtime === 'All' || t.runtime === runtime)
    && (!needle || `${t.name} ${t.description} ${t.runtime}`.toLowerCase().includes(needle)))
}

export function TemplatesPage() {
  usePageMeta('Templates', 'Deployment guides for common stacks on Rover, with the files and settings each one needs.')
  const [q, setQ] = useState('')
  const [category, setCategory] = useState('All')
  const [runtime, setRuntime] = useState('All')
  const results = useMemo(() => filterTemplates(q, category, runtime), [q, category, runtime])
  return (
    <>
      <PageHero eyebrow="Templates" title="Starting points for common stacks"
        lead="Each template is a guide: the files to create, the settings to use and the variables to set. No one-click repositories are published yet." />
      <Band tone="muted">
        <HStack gap={3} wrap="wrap" vAlign="end">
          <TextInput label="Search templates" value={q} onChange={setQ} startIcon="search" hasClear width={280} />
          <Selector label="Category" value={category} onChange={(v) => setCategory(v ?? 'All')} width={180}
            options={CATEGORIES.map((c) => ({ value: c, label: c === 'All' ? 'All categories' : c }))} />
          <Selector label="Runtime" value={runtime} onChange={(v) => setRuntime(v ?? 'All')} width={200}
            options={RUNTIMES.map((r) => ({ value: r, label: r === 'All' ? 'All runtimes' : r }))} />
        </HStack>
        <Text type="supporting" aria-live="polite">{results.length} of {TEMPLATES.length} templates</Text>
        {results.length === 0 ? (
          <EmptyState title="No templates match" description="Try a different search or clear the filters."
            actions={<Button label="Clear filters" onClick={() => { setQ(''); setCategory('All'); setRuntime('All') }} />} />
        ) : (
          <Grid columns={{ minWidth: 280 }} gap={4}>
            {results.map((t) => (
              <Card key={t.slug}>
                <VStack gap={2}>
                  <HStack gap={2} wrap="wrap"><Badge label={t.category} /><Badge label={t.runtime} variant="info" />
                    {!t.available ? <Badge label="Planned" variant="warning" /> : null}</HStack>
                  <Link href={`/templates/${t.slug}`} weight="semibold">{t.name}</Link>
                  <Text type="supporting">{t.description}</Text>
                </VStack>
              </Card>
            ))}
          </Grid>
        )}
      </Band>
    </>
  )
}

export function TemplatePage() {
  const { slug = '' } = useParams()
  const t = templateBySlug(slug)
  usePageMeta(t ? `${t.name} template` : 'Templates', t?.description)
  if (!t) return <Navigate to="/templates" replace />
  return (
    <>
      <Band>
        <Breadcrumbs variant="supporting"><BreadcrumbItem href="/templates">Templates</BreadcrumbItem><BreadcrumbItem isCurrent>{t.name}</BreadcrumbItem></Breadcrumbs>
        <VStack gap={3}>
          <HStack gap={2} wrap="wrap"><Badge label={t.category} /><Badge label={t.runtime} variant="info" /><Badge label="Guide · no repository" /></HStack>
          <Heading level={1}>{t.name}</Heading>
          <Text color="secondary" size="lg">{t.description}</Text>
          <HStack gap={3} wrap="wrap">
            {t.available ? <Button label="Deploy with these settings" variant="primary" href="/register" /> : null}
            <Button label="Full guide in the docs" variant="ghost" href={t.docs} />
          </HStack>
        </VStack>
      </Band>
      <Band tone="muted">
        <Heading level={2}>Service settings</Heading>
        <SpecTable label="Settings" columns={['Setting', 'Value']} rows={t.settings} />
        <Heading level={2}>Environment variables</Heading>
        {t.env.length ? (
          <MetadataList label={{ position: 'start', width: 220 }}>
            {t.env.map(([k, v]) => <MetadataListItem key={k} label={k}><Text>{v}</Text></MetadataListItem>)}
          </MetadataList>
        ) : <Text color="secondary">None required.</Text>}
      </Band>
      <Band>
        <Heading level={2}>Files</Heading>
        {t.files.map((f) => <Code key={f.path} code={f.code} language={f.lang} title={f.path} />)}
        <Heading level={2}>Deploy</Heading>
        <List density="compact">{t.steps.map((s, i) => <ListItem key={s} label={`${i + 1}. ${s}`} />)}</List>
      </Band>
      <CTABand title="Ready to deploy it?" secondary={{ label: 'More templates', href: '/templates' }} />
    </>
  )
}
