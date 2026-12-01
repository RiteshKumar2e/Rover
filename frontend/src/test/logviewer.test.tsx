import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { Providers, makeQueryClient } from '../app/Providers'
import { LogViewer } from '../features/logs/LogViewer'
import type { Deployment, LogLine } from '../types/api'
import { mockApi } from './utils'

/** Minimal controllable WebSocket: tests push messages and drop the connection. */
class FakeSocket {
  static all: FakeSocket[] = []
  onopen: (() => void) | null = null
  onmessage: ((ev: { data: string }) => void) | null = null
  onclose: ((ev: { code: number }) => void) | null = null
  url: string
  constructor(url: string) {
    this.url = url
    FakeSocket.all.push(this)
    setTimeout(() => this.onopen?.(), 0)
  }
  push(lines: LogLine[]) { act(() => this.onmessage?.({ data: JSON.stringify({ type: 'lines', lines }) })) }
  drop(code = 1006) { act(() => this.onclose?.({ code })) }
  close() { /* closed by the viewer on unmount */ }
}

const line = (id: number, message: string, level = 'info'): LogLine =>
  ({ id, ts: '2026-12-01T09:31:34Z', level, stream: 'build', message, deployment_id: 'd1' } as LogLine)

const DEP: Deployment = {
  id: 'd1', service_id: 's1', service_name: 'assessment', trigger: 'manual', status: 'live', build_status: 'succeeded',
  branch: 'main', commit_sha: '4c6454c20ebb', commit_message: 'Initial', image_ref: 'img', error_message: null,
  rollback_of_id: null, region: 'local', cancel_requested: false, created_at: '2026-12-01T09:31:16Z',
  started_at: '2026-12-01T09:31:26Z', completed_at: '2026-12-01T09:35:26Z', build_started: true, failure_stage: null,
}

function renderViewer() {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false } })
  return render(
    <Providers client={client}>
      <MemoryRouter><LogViewer serviceId="s1" /></MemoryRouter>
    </Providers>,
  )
}

beforeEach(() => {
  FakeSocket.all = []
  vi.stubGlobal('WebSocket', FakeSocket)
})
afterEach(() => vi.unstubAllGlobals())

describe('log viewer', () => {
  it('explains a hand-off failure instead of showing an empty log', async () => {
    const failed: Deployment = { ...DEP, status: 'failed', build_status: 'skipped', started_at: null, completed_at: null,
      image_ref: null, build_started: false, failure_stage: 'handoff',
      error_message: 'The build did not start. Rover could not submit the deployment to its build worker: job queue at 127.0.0.1:6379 did not accept the job (TimeoutError).' }
    mockApi({
      'GET /api/services/s1/deploys': { body: [failed] },
      'GET /api/services/s1/logs': { body: [] },
    })
    renderViewer()
    expect(await screen.findByText('Failed at: Hand-off to build worker')).toBeInTheDocument()
    expect(screen.getByText(/could not submit the deployment to its build worker\.$/)).toBeInTheDocument()
    expect(screen.getByText(/did not accept the job \(TimeoutError\)/)).toBeInTheDocument()
    expect(screen.getByText('Build did not start')).toBeInTheDocument()
    expect(await screen.findByText(/a worker never started this deployment/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Redeploy' })).toBeInTheDocument()
  })

  it('streams from the last line id, skips duplicates and resumes after a drop', async () => {
    mockApi({
      'GET /api/services/s1/deploys': { body: [DEP] },
      'GET /api/services/s1/logs': { body: [line(1, '==> Cloning RiteshKumar2e/Assesment (main)'), line(2, '#1 DONE 1.8s')] },
    })
    renderViewer()
    await waitFor(() => expect(FakeSocket.all).toHaveLength(1))
    expect(FakeSocket.all[0].url).toContain('after_id=2')
    FakeSocket.all[0].push([line(2, '#1 DONE 1.8s'), line(3, 'npm ERR! missing script: build', 'error')])
    expect(await screen.findByText('npm ERR! missing script: build')).toBeInTheDocument()
    expect(screen.getAllByText('#1 DONE 1.8s')).toHaveLength(1) // the repeated id 2 was not appended twice
    FakeSocket.all[0].drop()
    expect(await screen.findByText('Reconnecting…')).toBeInTheDocument()
    await waitFor(() => expect(FakeSocket.all).toHaveLength(2), { timeout: 3000 })
    expect(FakeSocket.all[1].url).toContain('after_id=3')
    // Platform steps are marked apart from process output.
    expect(screen.getByText('==> Cloning RiteshKumar2e/Assesment (main)').closest('li')).toHaveAttribute('data-platform', 'true')
  })

  it('filters by search with match navigation, clears the view without deleting, and toggles fullscreen', async () => {
    mockApi({
      'GET /api/services/s1/deploys': { body: [DEP] },
      'GET /api/services/s1/logs': { body: [line(1, 'vite v5 building'), line(2, 'dist/index.html built'), line(3, 'built in 3.2s')] },
    })
    renderViewer()
    await screen.findByText('vite v5 building')
    await userEvent.type(screen.getByLabelText('Search logs'), 'built')
    expect(await screen.findByText('2 of 3 lines')).toBeInTheDocument()
    expect(screen.getByText('2 matches')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next match' }))
    expect(screen.getByText('1/2')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next match' }))
    expect(screen.getByText('2/2')).toBeInTheDocument()
    expect(document.querySelectorAll('mark.is-current')).toHaveLength(1)
    await userEvent.clear(screen.getByLabelText('Search logs'))
    await userEvent.click(screen.getByRole('button', { name: 'Clear view (logs are kept)' }))
    expect(await screen.findByText('View cleared')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Download' })).toHaveAttribute('href', expect.stringContaining('/logs/download?stream=build&deployment_id=d1'))
    await userEvent.click(screen.getByRole('button', { name: 'Fullscreen' }))
    expect(document.querySelector('.logx--full')).not.toBeNull()
    await userEvent.keyboard('{Escape}')
    expect(document.querySelector('.logx--full')).toBeNull()
  })
})
