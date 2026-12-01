import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ME, mockApi, renderRoute } from './utils'

const EMPTY_OVERVIEW = {
  services: { total: 0, live: 0 },
  deployments: { total: 0, failed_this_period: 0 },
  period: { start: '2026-11-01T00:00:00Z', end: '2026-12-01T00:00:00Z' },
  usage: [
    { key: 'instance_hours', label: 'Instance hours', unit: 'hours', limit: 2000, used: 12.5, percent: 0.6, state: 'ok' },
    { key: 'bandwidth_gb', label: 'Bandwidth', unit: 'GB', limit: 10, used: null, percent: null, state: 'not_measured' },
    { key: 'build_minutes', label: 'Build minutes', unit: 'minutes', limit: 500, used: 3, percent: 0.6, state: 'ok' },
  ],
  service_health: [], recent_deployments: [], recent_activity: [],
}

describe('routing', () => {
  it('redirects signed-out visitors from the dashboard to sign in', async () => {
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } } })
    const { router } = renderRoute('/dashboard/services')
    // First test to load the dashboard chunks: allow for cold module transforms in the test runner.
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'), { timeout: 30_000 })
    expect(router.state.location.search).toContain('next=%2Fdashboard%2Fservices')
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
  }, 45_000)

  it('renders the public homepage with real CTAs', async () => {
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } }, 'GET /api/plans': { body: [] } })
    renderRoute('/')
    expect(await screen.findByRole('heading', { name: 'Ship from Git. See exactly what runs.' })).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Start building/ })[0]).toHaveAttribute('href', '/register')
  })
})

describe('login form', () => {
  it('shows validation errors without calling the API', async () => {
    const calls = mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } } })
    renderRoute('/login')
    await userEvent.click(await screen.findByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText('Enter a valid email address')).toBeInTheDocument()
    expect(calls.some((c) => c.url.includes('/api/auth/login'))).toBe(false)
  })

  it('signs in with the CSRF header and shows API errors', async () => {
    const calls = mockApi({
      'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'POST /api/auth/login': { status: 401, body: { detail: 'Incorrect email or password' } },
    })
    renderRoute('/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'ada@example.com')
    await userEvent.type(screen.getByLabelText('Password', { selector: 'input' }), 'wrong-password-1')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText('Incorrect email or password')).toBeInTheDocument()
    const login = calls.find((c) => c.url.includes('/api/auth/login'))!
    expect((login.init?.headers as Record<string, string>)['X-Rover-Client']).toBe('web')
    expect(JSON.parse(String(login.init?.body))).toEqual({ email: 'ada@example.com', password: 'wrong-password-1' })
  })
})

describe('dashboard', () => {
  it('shows real overview data and honest empty and unmeasured states', async () => {
    mockApi({
      'GET /api/auth/session': { body: { authenticated: true, me: ME } },
      'GET /api/orgs/org1/overview': { body: EMPTY_OVERVIEW },
      'GET /api/orgs/org1/projects': { body: [] },
      'GET /api/notifications': { body: [] },
    })
    renderRoute('/dashboard')
    expect(await screen.findByText('No services yet')).toBeInTheDocument()
    expect(screen.getByText('Active services')).toBeInTheDocument()
    expect(screen.getByText('Not metered yet on this installation.')).toBeInTheDocument()
    expect(screen.getByText('No deployments yet')).toBeInTheDocument()
  })

  it('creates a project from the projects page', async () => {
    const projects: unknown[] = []
    const calls = mockApi({
      'GET /api/auth/session': { body: { authenticated: true, me: ME } },
      'GET /api/orgs/org1/projects': () => ({ body: projects }),
      'GET /api/notifications': { body: [] },
      'POST /api/orgs/org1/projects': (_url, init) => {
        const p = { id: 'p1', organization_id: 'org1', service_count: 0, description: '',
          created_at: '2026-11-30T00:00:00Z', updated_at: '2026-11-30T00:00:00Z', ...JSON.parse(String(init?.body)) }
        projects.push(p)
        return { status: 201, body: p }
      },
    })
    renderRoute('/dashboard/projects')
    expect(await screen.findByText('No projects yet')).toBeInTheDocument()
    await userEvent.click(screen.getAllByRole('button', { name: 'New project' })[0])
    await userEvent.type(await screen.findByLabelText('Name'), 'Storefront')
    await userEvent.click(screen.getByRole('button', { name: 'Create project' }))
    expect(await screen.findByRole('link', { name: 'Storefront' })).toBeInTheDocument()
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1)
  })

  it('shows a setup state instead of a fake GitHub connection', async () => {
    mockApi({
      'GET /api/auth/session': { body: { authenticated: true, me: ME } },
      'GET /api/github/status': { body: { configured: false, missing: ['GITHUB_APP_ID', 'GITHUB_WEBHOOK_SECRET'],
        install_url: null, webhook_url: 'http://x/api/github/webhook', setup_url: 'http://x/api/github/setup' } },
      'GET /api/orgs/org1/projects': { body: [] },
      'GET /api/notifications': { body: [] },
      'GET /api/plans': { body: [] },
    })
    renderRoute('/dashboard/services/new')
    expect(await screen.findByText('GitHub is not connected on this Rover installation')).toBeInTheDocument()
    expect(screen.getByText(/GITHUB_APP_ID, GITHUB_WEBHOOK_SECRET/)).toBeInTheDocument()
  })
})

describe('launch checklist', () => {
  it('renders a 404 page inside the site layout with a title', async () => {
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } } })
    renderRoute('/no/such/page')
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('Page not found · Rover')) // set in an effect after render
    expect(screen.getByRole('link', { name: 'Go home' })).toHaveAttribute('href', '/')
  })

  it('shows the cookie notice once and remembers the choice', async () => {
    localStorage.clear()
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } }, 'GET /api/plans': { body: [] } })
    const first = renderRoute('/pricing')
    await userEvent.click(await screen.findByRole('button', { name: 'Got it' }))
    expect(screen.queryByRole('button', { name: 'Got it' })).not.toBeInTheDocument()
    first.unmount()
    renderRoute('/pricing')
    await screen.findByRole('heading', { name: 'Pricing' })
    expect(screen.queryByRole('button', { name: 'Got it' })).not.toBeInTheDocument()
  })

  it('sends the empty honeypot field with sign-up', async () => {
    const calls = mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'POST /api/auth/register': { status: 400, body: { detail: 'Registration failed' } } })
    renderRoute('/register')
    await userEvent.type(await screen.findByLabelText('Email'), 'new@example.com')
    await userEvent.type(screen.getByLabelText('Password', { selector: 'input' }), 'correct-horse-9')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText('Registration failed')).toBeInTheDocument()
    const body = JSON.parse(String(calls.find((c) => c.url.includes('/register'))!.init?.body))
    expect(body.website).toBe('')
  })
})
