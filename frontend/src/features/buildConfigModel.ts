import { useQuery } from '@tanstack/react-query'
import { get } from '../services/api'
import type { Detection, OverridableField, Runtime } from '../types/api'

export interface Candidate { root: string; detection: Detection; score: number; reasons: string[] }
export interface Inspection {
  commit_sha: string
  cached: boolean
  truncated: boolean
  empty: boolean
  monorepo: boolean
  workspace_tool: string | null
  notes: string[]
  recommended_root: string | null
  candidates: Candidate[]
  selected?: { root: string; detection: Detection | null; error: string | null }
}

/** Runtimes Rover builds itself. Others are detected but need a Dockerfile. */
export const RUNTIMES: { value: Runtime; label: string; description: string }[] = [
  { value: 'auto', label: 'Auto-detect', description: 'Detected from the repository on every build' },
  { value: 'node', label: 'Node.js', description: 'React, Vite, Express… · npm, pnpm, yarn or bun' },
  { value: 'python', label: 'Python', description: 'requirements.txt, pyproject.toml (uv, poetry) or Pipfile' },
  { value: 'go', label: 'Go', description: 'go.mod' },
  { value: 'rust', label: 'Rust', description: 'Cargo.toml' },
  { value: 'java', label: 'Java', description: 'Maven (pom.xml) or Gradle' },
  { value: 'docker', label: 'Docker', description: 'Your Dockerfile' },
]

/** Framework shortcuts in the runtime list: they pick the runtime and fill in its usual commands. Rover
 * still installs dependencies itself and, for Django, builds a bundled front-end and collects static files. */
export const PRESETS: { value: string; label: string; description: string; runtime: Runtime; build_command: string; start_command: string }[] = [
  { value: 'preset:next', label: 'Next.js', description: 'Node.js · next build, then next start', runtime: 'node',
    build_command: 'npm run build', start_command: '' },
  { value: 'preset:django', label: 'Django', description: 'Python · gunicorn; front-end and collectstatic handled', runtime: 'python',
    build_command: '', start_command: '' },
]

/** The runtime list with the framework shortcuts after Node.js and Python. */
export const RUNTIME_CHOICES = RUNTIMES.flatMap((r) => [
  r, ...PRESETS.filter((p) => p.runtime === r.value).map(({ value, label, description }) => ({ value, label, description })),
])

export const runtimeLabel = (r: string) => RUNTIMES.find((x) => x.value === r)?.label ?? r.charAt(0).toUpperCase() + r.slice(1)

export function useInspection(p: {
  installationId: string; repo: string; branch: string; commit: string; root: string; runtime: Runtime | null
}) {
  const enabled = !!p.installationId && !!p.repo && !!p.branch
  const q = new URLSearchParams({ repo: p.repo, branch: p.branch, root: p.root })
  if (p.commit.length === 40) q.set('commit_sha', p.commit)
  if (p.runtime && p.runtime !== 'auto') q.set('runtime', p.runtime)
  return useQuery({
    queryKey: ['inspect', p.installationId, p.repo, p.branch, p.commit, p.root, p.runtime],
    queryFn: () => get<Inspection>(`/api/github/installations/${p.installationId}/inspect?${q}`),
    enabled,
    staleTime: 60_000,
    retry: false,
  })
}

/** The configuration value a detection suggests for a field. */
export function suggestedValue(d: Detection, field: OverridableField): string {
  switch (field) {
    case 'runtime': return d.runtime
    case 'port': return String(d.port)
    case 'root_directory': return ''
    default: return d[field] ?? ''
  }
}

export function rootOptions(insp: Inspection | undefined) {
  return (insp?.candidates ?? []).map((c) => ({
    value: c.root || '.',
    label: c.root || 'Repository root',
    description: [
      `${runtimeLabel(c.detection.runtime)}${c.detection.framework ? ` (${c.detection.framework})` : ''}`,
      c.root === insp?.recommended_root ? 'Recommended' : null,
      c.detection.supported ? null : 'Needs a Dockerfile',
    ].filter(Boolean).join(' · '),
    disabled: false,
  }))
}
