export type Role = 'owner' | 'admin' | 'member'

export interface User {
  id: string
  email: string
  name: string
  email_verified: boolean
  is_admin: boolean
  has_password?: boolean
  created_at: string
}

export interface Org {
  id: string
  name: string
  slug: string
  role: Role
  is_personal: boolean
}

export interface Me {
  user: User
  organizations: Org[]
}

export type ProjectLifecycleStatus = 'active' | 'suspending' | 'suspended' | 'resuming' | 'suspend_failed' | 'resume_failed'

export interface Project {
  id: string
  organization_id: string
  name: string
  description: string
  service_count: number
  lifecycle_status: ProjectLifecycleStatus
  suspended_at: string | null
  created_at: string
  updated_at: string
}

export interface ProjectOperationItem {
  service_id: string
  service_name: string | null
  /** The service's status when the operation started. */
  prior_status: string
  /** stop / start: a worker job on the real container; none: nothing was running. */
  action: 'stop' | 'start' | 'none'
  status: 'pending' | 'done' | 'failed'
  detail: string | null
}

export interface ProjectOperation {
  id: string
  kind: 'suspend' | 'resume'
  status: 'running' | 'succeeded' | 'partial' | 'failed'
  error: string | null
  created_at: string
  finished_at: string | null
  items: ProjectOperationItem[]
}

export interface ProjectLifecycle {
  project_id: string
  lifecycle_status: ProjectLifecycleStatus
  suspended_at: string | null
  services: { id: string; name: string; status: ServiceStatus; status_before_suspend: string | null }[]
  operation: ProjectOperation | null
}

export type ServiceStatus = 'created' | 'deploying' | 'live' | 'failed' | 'stopped' | 'suspended' | 'deleted'
export type Runtime = 'auto' | 'node' | 'python' | 'go' | 'rust' | 'java' | 'docker' | 'static'
export type OverridableField = 'runtime' | 'root_directory' | 'build_command' | 'start_command' | 'publish_directory' | 'port'

export interface Detection {
  runtime: string
  framework: string | null
  language_version: string | null
  package_manager: string | null
  build_command: string
  start_command: string
  publish_directory: string
  port: number
  notes: string[]
  evidence: string[]
  confidence: 'high' | 'medium' | 'low'
  supported: boolean
  http: boolean
}

export interface ServiceConfig {
  runtime: Runtime
  root_directory: string
  build_command: string
  start_command: string
  publish_directory: string
  dockerfile_path: string
  port: number
  health_check_path: string
  overridden_fields: OverridableField[]
  detection: Detection | null
  detected_commit_sha: string | null
  detected_at: string | null
}

export interface Service {
  id: string
  organization_id: string
  project_id: string
  name: string
  slug: string
  kind: 'web_service' | 'static_site'
  status: ServiceStatus
  region: string
  instance_type: string
  auto_deploy: boolean
  current_deployment_id: string | null
  url: string
  url_is_temporary?: boolean
  container_started_at: string | null
  created_at: string
  updated_at: string
  config: ServiceConfig | null
  repository: { provider: 'github_app' | 'public_git'; repo_full_name: string; branch: string; url: string } | null
}

export type DeployStatus =
  | 'queued' | 'preparing' | 'building' | 'deploying' | 'live' | 'failed' | 'cancelled' | 'superseded'

export interface Deployment {
  id: string
  service_id: string
  service_name: string | null
  trigger: 'manual' | 'git_push' | 'redeploy' | 'rollback'
  status: DeployStatus
  build_status: string
  branch: string
  commit_sha: string | null
  commit_message: string | null
  image_ref: string | null
  error_message: string | null
  rollback_of_id: string | null
  region: string
  cancel_requested: boolean
  created_at: string
  started_at: string | null
  completed_at: string | null
  /** True once a worker picked the job up; false means the build never started. */
  build_started?: boolean
  /** Where a failed deployment stopped; null unless status is "failed". */
  failure_stage?: 'handoff' | 'prepare' | 'build' | 'deploy' | null
}

export interface DeploymentEvent {
  id: string
  deployment_id?: string
  commit_sha?: string | null
  from_status: string | null
  to_status: string
  message: string
  created_at: string
}

export interface ActivityItem {
  id: string
  kind: 'deploy' | 'service' | 'env' | 'domain' | 'deployment' | string
  action: string
  status: string | null
  title: string
  detail: string | null
  deployment_id: string | null
  commit_sha: string | null
  actor: string | null
  created_at: string
}

export interface LogLine {
  id: number
  ts: string
  level: 'info' | 'warn' | 'error'
  stream: 'build' | 'deploy' | 'runtime'
  message: string
  deployment_id: string | null
}

export interface EnvVar {
  id: string
  key: string
  is_secret: boolean
  value: string | null
  updated_at: string
}

export interface Domain {
  id: string
  service_id: string
  service_name?: string
  hostname: string
  kind: 'generated' | 'custom' | 'tunnel'
  verified: boolean
  verified_at: string | null
  last_checked_at: string | null
  certificate_status: 'requested' | 'not_configured' | 'awaiting_verification' | 'pending' | 'issued' | 'failed' | 'edge'
  dns_instructions: {
    txt_record: { name: string; value: string }
    cname_record: { name: string; value: string | null }
  } | null
  created_at: string
}

export interface QuotaLine {
  key: string
  label: string
  unit: string
  limit: number
  used: number | null
  percent: number | null
  state: 'ok' | 'warning' | 'exceeded' | 'unlimited' | 'not_measured' | 'limit'
}

export interface Plan {
  id: string
  slug: string
  name: string
  description: string
  price_cents_monthly: number
  is_available: boolean
  entitlements: { key: string; label: string; value: number; unit: string }[]
}

export interface Overview {
  services: { total: number; live: number }
  deployments: { total: number; failed_this_period: number }
  period: { start: string; end: string }
  usage: QuotaLine[]
  service_health: { id: string; name: string; status: ServiceStatus; url: string }[]
  recent_deployments: Deployment[]
  recent_activity: { id: string; action: string; target_type: string | null; target_id: string | null; created_at: string }[]
}

export interface Usage {
  plan: Plan
  period: { start: string; end: string }
  lines: QuotaLine[]
  history: { period_start: string; totals: Record<string, number> }[]
}

export interface Metrics {
  available: boolean
  reason: string | null
  uptime_since: string | null
  latest: {
    ts: string
    cpu_percent: number | null
    memory_bytes: number | null
    memory_limit_bytes: number | null
    net_rx_bytes: number | null
    net_tx_bytes: number | null
    restart_count: number | null
    healthy: boolean | null
  } | null
  samples: { ts: string; cpu_percent: number | null; memory_bytes: number | null }[]
}

export interface Notification {
  id: string
  kind: string
  title: string
  body: string
  link: string | null
  read: boolean
  created_at: string
}

export interface GitHubStatus {
  configured: boolean
  missing: string[]
  install_url: string | null
  webhook_url: string
  setup_url: string
  app_url?: string | null
  ownership_check?: 'github_user' | 'fresh_installation'
  repository_policy?: 'authorized' | 'allowlist'
}

export interface GitHubInstallation {
  id: string
  installation_id: number
  account_login: string
  account_type: string
  suspended: boolean
  repository_selection?: 'all' | 'selected' | null
  manage_url?: string
  connected_at?: string | null
}

export interface GitHubRepo {
  full_name: string
  owner?: string
  private: boolean
  visibility?: string
  default_branch: string
  updated_at?: string | null
  archived?: boolean
}

export interface PublicConfig {
  deployment_base_domain: string
  url_scheme: string
  github_app_configured: boolean
  email_backend: string
  custom_domain_target: string | null
}
