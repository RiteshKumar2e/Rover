import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ME, mockApi, renderRoute } from './utils'

const svc = (id: string, name: string, status: string) => ({
  id, name, status, slug: name, url: `https://${name}.riteshkr.xyz`, organization_id: 'org1', project_id: 'p1',
  kind: 'web_service', region: 'local', instance_type: 'free', auto_deploy: true, current_deployment_id: 'd1',
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', config: { runtime: 'node' },
  repository: { provider: 'public_git', repo_full_name: 'acme/api', branch: 'main', url: '' },
})

const project = (lifecycle_status: string, services: unknown[]) => ({
  id: 'p1', organization_id: 'org1', name: 'Shop', description: '', service_count: services.length,
  lifecycle_status, suspended_at: lifecycle_status === 'suspended' ? '2026-12-01T10:00:00Z' : null,
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', services,
})

const lifecycle = (lifecycle_status: string, services: unknown[], operation: unknown = null) => ({
  project_id: 'p1', lifecycle_status, suspended_at: null, services, operation,
})

afterEach(() => vi.unstubAllGlobals())

describe('project danger zone', () => {
  it('suspends after confirmation, showing how many services will stop', async () => {
    const services = [svc('s1', 'api', 'live'), svc('s2', 'web', 'live'), svc('s3', 'cron', 'stopped')]
    const calls = mockApi({
      'GET /api/auth/session': { body: { authenticated: true, me: ME } },
      'GET /api/projects/p1/lifecycle': { body: lifecycle('active', []) },
      'GET /api/projects/p1': { body: project('active', services) },
      'POST /api/projects/p1/suspend': {
        status: 202,
        body: lifecycle('suspending', [], {
          id: 'op1', kind: 'suspend', status: 'running', error: null, created_at: '2026-12-01T10:00:00Z', finished_at: null,
          items: [{ service_id: 's1', service_name: 'api', prior_status: 'live', action: 'stop', status: 'pending', detail: null }],
        }),
      },
    })
    renderRoute('/dashboard/projects/p1')
    // The project page is lazy-loaded; under a full parallel suite on a laptop that can exceed the global 8 s.
    await userEvent.click(await screen.findByRole('button', { name: 'Suspend project' }, { timeout: 20000 }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('2 running services will be stopped:')).toBeInTheDocument()
    expect(within(dialog).getByText(/1 service is not running/)).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(false) // nothing happens before confirming
    await userEvent.click(within(dialog).getByRole('button', { name: 'Suspend project' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url.endsWith('/api/projects/p1/suspend'))).toBe(true))
    expect(await screen.findByText('Suspending project…')).toBeInTheDocument()
  })

  it('offers Resume on a suspended project and explains what stays stopped', async () => {
    const services = [svc('s1', 'api', 'suspended'), svc('s3', 'cron', 'suspended')]
    mockApi({
      'GET /api/auth/session': { body: { authenticated: true, me: ME } },
      'GET /api/projects/p1/lifecycle': { body: lifecycle('suspended', [
        { id: 's1', name: 'api', status: 'suspended', status_before_suspend: 'live' },
        { id: 's3', name: 'cron', status: 'suspended', status_before_suspend: 'stopped' },
      ]) },
      'GET /api/projects/p1': { body: project('suspended', services) },
    })
    renderRoute('/dashboard/projects/p1')
    expect(await screen.findByText('This project is suspended')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Suspend project' })).toBeNull()
    await userEvent.click(await screen.findByRole('button', { name: 'Resume project' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('1 service will be started and health-checked:')).toBeInTheDocument()
    expect(within(dialog).getByText(/cron was stopped before and will stay stopped/)).toBeInTheDocument()
  })

  it('requires the exact project name to delete and sends it as confirmation', async () => {
    const calls = mockApi({
      'GET /api/auth/session': { body: { authenticated: true, me: ME } },
      'GET /api/projects/p1/lifecycle': { body: lifecycle('active', []) },
      'GET /api/projects/p1': { body: project('active', []) },
      'DELETE /api/projects/p1': { status: 204 },
      'GET /api/orgs/org1/projects': { body: [] },
    })
    renderRoute('/dashboard/projects/p1')
    await userEvent.click(await screen.findByRole('button', { name: 'Delete project' }))
    const dialog = await screen.findByRole('dialog')
    const confirm = within(dialog).getByRole('button', { name: 'Delete project' })
    await userEvent.type(within(dialog).getByRole('textbox'), 'shop')
    expect(confirm).toHaveAttribute('aria-disabled', 'true')
    await userEvent.clear(within(dialog).getByRole('textbox'))
    await userEvent.type(within(dialog).getByRole('textbox'), 'Shop')
    expect(confirm).not.toHaveAttribute('aria-disabled', 'true')
    await userEvent.click(confirm)
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.url.endsWith('/api/projects/p1?confirm=Shop'))).toBe(true))
  })

  it('explains why a project with services cannot be deleted', async () => {
    const calls = mockApi({
      'GET /api/auth/session': { body: { authenticated: true, me: ME } },
      'GET /api/projects/p1/lifecycle': { body: lifecycle('active', []) },
      'GET /api/projects/p1': { body: project('active', [svc('s1', 'api', 'live')]) },
    })
    renderRoute('/dashboard/projects/p1')
    await userEvent.click(await screen.findByRole('button', { name: 'Delete project' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('This project still has services')).toBeInTheDocument()
    expect(within(dialog).queryByRole('textbox')).toBeNull()
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
  })
})
