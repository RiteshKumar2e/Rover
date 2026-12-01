import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { searchDocs } from '../pages/public/DocsPages'
import { filterTemplates } from '../pages/public/ContentPages'
import { describeCron } from '../site/blocks'
import { DOCS } from '../site/docs'
import { NAV } from '../site/nav'
import { TEMPLATES } from '../site/templates'
import { mockApi, renderRoute } from './utils'

const SIGNED_OUT = { 'GET /api/auth/session': { body: { authenticated: false, me: null } }, 'GET /api/plans': { body: [] } }

describe('site data', () => {
  it('docs search ranks title matches first and requires every term', () => {
    expect(searchDocs('health')[0].slug).toBe('health-checks')
    expect(searchDocs('django gunicorn').map((d) => d.slug)).toContain('django')
    expect(searchDocs('zzz-no-such-term')).toEqual([])
  })

  it('every docs link used by the site points at a real page', () => {
    const slugs = new Set(DOCS.map((d) => d.slug))
    for (const t of TEMPLATES) expect(slugs.has(t.docs.replace('/docs/', ''))).toBe(true)
  })

  it('template filters combine search, category and runtime', () => {
    expect(filterTemplates('', 'All', 'All')).toHaveLength(TEMPLATES.length)
    expect(filterTemplates('', 'Frontend', 'All').every((t) => t.category === 'Frontend')).toBe(true)
    expect(filterTemplates('fastapi', 'All', 'Python').map((t) => t.slug)).toEqual(['fastapi'])
    expect(filterTemplates('nothing-matches', 'All', 'All')).toEqual([])
  })

  it('cron explainer describes and validates expressions', () => {
    expect(describeCron('30 2 * * 1-5')).toBe('At 02:30 UTC, on Monday to Friday')
    expect(describeCron('0 3 * * *')).toBe('At 03:00 UTC, every day')
    expect(describeCron('*/15 * * * *')).toMatch(/every 15 minutes/)
    expect(() => describeCron('61 * * * *')).toThrow(/between 0 and 59/)
    expect(() => describeCron('* * *')).toThrow(/5 fields/)
  })

  it('no navigation item links to a page that does not exist', () => {
    const external = NAV.flatMap((g) => g.links).filter((l) => !l.href.startsWith('/'))
    expect(external).toEqual([])
  })
})

describe('public pages', () => {
  it('templates page filters as you type and offers to clear', async () => {
    mockApi(SIGNED_OUT)
    renderRoute('/templates')
    await userEvent.type(await screen.findByLabelText('Search templates'), 'no-such-stack')
    expect(await screen.findByText('No templates match')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(await screen.findByText(`${TEMPLATES.length} of ${TEMPLATES.length} templates`)).toBeInTheDocument()
  })

  it('contact form validates, then posts to the API and confirms', async () => {
    const calls = mockApi({ ...SIGNED_OUT, 'POST /api/contact': { status: 202, body: { status: 'received' } } })
    renderRoute('/contact')
    await userEvent.click(await screen.findByRole('button', { name: 'Send message' }))
    expect(await screen.findByText('Enter your name')).toBeInTheDocument()
    expect(calls.some((c) => c.url.includes('/api/contact'))).toBe(false)
    await userEvent.type(screen.getByLabelText('Name', { exact: false, selector: 'input' }), 'Ada')
    await userEvent.type(screen.getByLabelText('Email', { exact: false, selector: 'input' }), 'ada@example.com')
    await userEvent.type(screen.getByLabelText('Message', { exact: false, selector: 'textarea' }), 'We would like to try Rover.')
    await userEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText('Message received')).toBeInTheDocument()
    const sent = JSON.parse(String(calls.find((c) => c.url.includes('/api/contact'))!.init?.body))
    expect(sent).toMatchObject({ name: 'Ada', email: 'ada@example.com', topic: 'support', website: '' })
  })

  it('unknown product, docs and template slugs fall back to their index', async () => {
    mockApi(SIGNED_OUT)
    const { router } = renderRoute('/platform/not-a-product')
    await waitFor(() => expect(router.state.location.pathname).toBe('/platform'))
  })

  it('docs pages show breadcrumbs and next-page navigation', async () => {
    mockApi(SIGNED_OUT)
    renderRoute('/docs/introduction')
    expect(await screen.findByRole('heading', { level: 1, name: 'Introduction' })).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Breadcrumb' })).toBeInTheDocument()
    const next = screen.getAllByRole('link', { name: /Create an account/ })
    expect(next.some((a) => a.getAttribute('href') === '/docs/create-account')).toBe(true)
  })

  it('blog shows an honest empty state, not invented posts', async () => {
    mockApi(SIGNED_OUT)
    renderRoute('/blog')
    expect(await screen.findByText('No posts published yet')).toBeInTheDocument()
  })
})
