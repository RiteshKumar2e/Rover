import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { DetectionSummary, FieldHint } from '../features/buildConfig'
import { PRESETS, RUNTIMES, RUNTIME_CHOICES, rootOptions, runtimeLabel, suggestedValue, type Inspection } from '../features/buildConfigModel'
import { configErrors } from '../pages/dashboard/NewServicePage'
import type { Detection } from '../types/api'

const det = (o: Partial<Detection> = {}): Detection => ({
  runtime: 'node', framework: 'express', language_version: null, package_manager: 'pnpm',
  build_command: 'pnpm install --frozen-lockfile', start_command: 'pnpm run start', publish_directory: '', port: 10000,
  notes: [], evidence: ['package.json', 'pnpm-lock.yaml'], confidence: 'high', supported: true, http: true, ...o,
})

const INSPECTION: Inspection = {
  commit_sha: 'a'.repeat(40), cached: false, truncated: false, empty: false, monorepo: true, workspace_tool: 'pnpm',
  notes: [], recommended_root: 'apps/web',
  candidates: [
    { root: 'apps/web', detection: det({ framework: 'vite', start_command: 'node .rover/spa-server.mjs dist', publish_directory: 'dist' }), score: 70, reasons: [] },
    { root: '', detection: det({ start_command: '' }), score: -5, reasons: [] },
    { root: 'legacy', detection: det({ runtime: 'ruby', supported: false }), score: -30, reasons: [] },
  ],
}

describe('build configuration helpers', () => {
  it('lists only runtimes Rover can build, with Go, Rust and Java', () => {
    const values = RUNTIMES.map((r) => r.value)
    expect(values).toEqual(expect.arrayContaining(['go', 'rust', 'java', 'docker']))
    expect(values).not.toContain('static')
    expect(values).not.toContain('ruby')
    expect(runtimeLabel('java')).toBe('Java')
    expect(runtimeLabel('php')).toBe('Php')
  })

  it('offers Next.js and Django as shortcuts under their runtimes', () => {
    const labels = RUNTIME_CHOICES.map((r) => r.label)
    expect(labels.indexOf('Next.js')).toBe(labels.indexOf('Node.js') + 1)
    expect(labels.indexOf('Django')).toBe(labels.indexOf('Python') + 1)
    expect(PRESETS.find((p) => p.label === 'Next.js')?.runtime).toBe('node')
    expect(PRESETS.find((p) => p.label === 'Django')?.runtime).toBe('python')
  })

  it('maps detection to field values', () => {
    expect(suggestedValue(det(), 'start_command')).toBe('pnpm run start')
    expect(suggestedValue(det(), 'port')).toBe('10000')
    expect(suggestedValue(det(), 'runtime')).toBe('node')
  })

  it('offers candidate folders with the recommendation and unsupported ones marked', () => {
    const opts = rootOptions(INSPECTION)
    expect(opts[0]).toMatchObject({ value: 'apps/web', label: 'apps/web' })
    expect(opts[0].description).toContain('Recommended')
    expect(opts[1]).toMatchObject({ value: '.', label: 'Repository root' })
    expect(opts[2].description).toContain('Needs a Dockerfile')
  })

  it('requires a start command for compiled runtimes', () => {
    const base = { name: 'svc', runtime: 'go' as const, region: '', root_directory: '', build_command: '', start_command: '',
      publish_directory: '', dockerfile_path: 'Dockerfile', port: '10000', health_check_path: '/', instance_type: 'free' }
    expect(configErrors(base, []).start_command).toBe('Required for Go')
    expect(configErrors({ ...base, start_command: '/app/server' }, []).start_command).toBeUndefined()
    expect(configErrors({ ...base, runtime: 'node' }, []).start_command).toBeUndefined()
  })
})

describe('suggestion UI', () => {
  it('shows evidence and confidence, and is honest about unsupported runtimes', () => {
    const { rerender } = render(<DetectionSummary detection={det({ notes: ['Uses workspace packages'] })} />)
    expect(screen.getByText(/Detected Node.js · express · pnpm/)).toBeInTheDocument()
    expect(screen.getByText(/Confidence high\. Based on package.json, pnpm-lock.yaml/)).toBeInTheDocument()
    expect(screen.getByText('Uses workspace packages')).toBeInTheDocument()
    rerender(<DetectionSummary detection={det({ runtime: 'ruby', framework: null, package_manager: null, supported: false })} />)
    expect(screen.getByText(/cannot build it natively yet/)).toBeInTheDocument()
    rerender(<DetectionSummary detection={null} error="No go project files found in 'apps/api'" />)
    expect(screen.getByText("No go project files found in 'apps/api'")).toBeInTheDocument()
  })

  it('marks suggested values and offers the suggestion for overrides without applying it', async () => {
    const onUse = vi.fn()
    const { rerender } = render(<FieldHint value="pnpm run start" suggestion="pnpm run start" isOverride={false} onUseSuggestion={onUse} />)
    expect(screen.getByText('Suggested by Rover')).toBeInTheDocument()
    rerender(<FieldHint value="node custom.js" suggestion="pnpm run start" isOverride onUseSuggestion={onUse} />)
    expect(screen.getByText('Your value. Suggested:')).toBeInTheDocument()
    expect(onUse).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Use suggestion' }))
    expect(onUse).toHaveBeenCalledOnce()
  })
})
