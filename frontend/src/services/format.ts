export function shortSha(sha: string | null | undefined): string {
  return sha ? sha.slice(0, 7) : '—'
}

export function bytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let v = n
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(v >= 10 || i === 0 ? 0 : 1)} ${units[i]}`
}

export function duration(start: string | null, end: string | null): string {
  if (!start) return '—'
  const ms = (end ? new Date(end).getTime() : Date.now()) - new Date(start).getTime()
  const s = Math.max(0, Math.round(ms / 1000))
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  if (m < 60) return `${m}m ${s % 60}s`
  const h = Math.floor(m / 60)
  return `${h}h ${m % 60}m`
}

export function quotaValue(value: number, unit: string): string {
  if (value === -1) return 'Unlimited'
  const n = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value)
  if (unit === 'count') return n
  if (unit === 'millicores') return `${(value / 1000).toLocaleString('en-US')} vCPU`
  // Whole or tenth gigabytes read as GB (2048 -> 2 GB, 2560 -> 2.5 GB); anything else stays in MB (750 MB).
  if (unit === 'MB' && value >= 1024 && Number.isInteger((value * 10) / 1024)) return `${(value / 1024).toLocaleString('en-US')} GB`
  return `${n} ${unit}`
}

export const TRIGGER_LABEL: Record<string, string> = {
  manual: 'Manual deploy',
  git_push: 'Git push',
  redeploy: 'Redeploy',
  rollback: 'Rollback',
}

export function actionLabel(action: string): string {
  return action.replace(/[._]/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}
