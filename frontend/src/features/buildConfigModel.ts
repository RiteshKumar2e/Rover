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
  { value: 'node', label: 'Node.js', description: 'package.json · npm, pnpm, yarn or bun' },
  { value: 'python', label: 'Python', description: 'requirements.txt, pyproject.toml (uv, poetry) or Pipfile' },
  { value: 'go', label: 'Go', description: 'go.mod' },
  { value: 'rust', label: 'Rust', description: 'Cargo.toml' },
  { value: 'java', label: 'Java', description: 'Maven (pom.xml) or Gradle' },
  { value: 'docker', label: 'Docker', description: 'Your Dockerfile' },
  { value: 'static', label: 'Static site', description: 'Build output served by Rover' },
]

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
