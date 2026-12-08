import { ApiError } from '../services/api'
import type { DeployStatus, QuotaLine, ServiceStatus } from '../types/api'

export interface AdminUser {
  id: string
  email: string
  name: string
  created_at: string
  email_verified: boolean
  is_admin: boolean
  deleted: boolean
  suspended: boolean
  suspended_at: string | null
  suspended_reason: string | null
  sign_in_methods: string[]
  last_sign_in_at: string | null
  active_sessions: number
  plan: string | null
  workspaces: number
  projects: number
  services: number
  live_services: number
  deployments: number
  failed_deployments: number
  last_deploy_at: string | null
  github_connected: boolean
  usage: QuotaLine[]
  cpu_peak_percent: number | null
}

export interface AdminUsers {
  summary: {
    users: number
    verified: number
    new_last_7_days: number
    active_last_7_days: number
    with_live_services: number
    github_connected: number
    suspended: number
    near_or_over_limit: number
  }
  users: AdminUser[]
}

export interface AdminUserDetail extends AdminUser {
  workspaces_list: { id: string; name: string; role: string; is_personal: boolean; plan: string | null }[]
  projects_list: { id: string; name: string; status: string; created_at: string }[]
  services_list: {
    id: string; name: string; status: ServiceStatus; region: string; url: string; repository: string | null
    project: string | null; created_at: string; last_active_at: string | null
  }[]
  deployments_list: {
    id: string; service_name: string | null; status: DeployStatus; trigger: string; commit_sha: string | null
    commit_message: string | null; error_message: string | null; failure_stage: string | null; created_at: string
  }[]
  usage_lines: QuotaLine[]
  activity: { id: string; action: string; target_type: string | null; by_admin: boolean
    details: Record<string, unknown>; created_at: string }[]
  plans: { slug: string; name: string }[]
}

export interface ContactMessage {
  id: string; name: string; email: string; topic: string; message: string
  status: 'new' | 'read' | 'resolved'; created_at: string
}

export interface AuditEntry {
  id: string; action: string; actor_email: string | null; workspace: string | null
  target_type: string | null; target_id: string | null; details: Record<string, unknown>; created_at: string
}

export const SIGN_IN_LABEL: Record<string, string> = { password: 'Email', github: 'GitHub', google: 'Google' }

export function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback
}

/** "instance_hours 92%" style: the usage line closest to its limit, or null when all are fine. */
export function worstUsage(lines: QuotaLine[]): QuotaLine | null {
  const measured = lines.filter((l) => l.percent != null)
  if (!measured.length) return null
  return measured.reduce((a, b) => ((b.percent ?? 0) > (a.percent ?? 0) ? b : a))
}

/** Compact one-line view of an audit entry's details, e.g. "plan: pro · workspaces: 1". */
export function detailText(details: Record<string, unknown>): string {
  return Object.entries(details)
    .filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${Array.isArray(v) ? v.length : typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
    .join(' · ')
}
