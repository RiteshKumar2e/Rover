import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Code } from '@astryxdesign/core/Code'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { List, ListItem } from '@astryxdesign/core/List'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { Grid } from '@astryxdesign/core/Grid'
import { SelectableCard } from '@astryxdesign/core/SelectableCard'
// Radio semantics for mutually exclusive cards (what Astryx's own card group provides).
import { SelectableCardInputContext } from '@astryxdesign/core/internal/selectable-card'
import { Selector } from '@astryxdesign/core/Selector'
import { Step, Stepper } from '@astryxdesign/core/Stepper'
import { Tab, TabList } from '@astryxdesign/core/TabList'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useOrgId, useSession } from '../../app/session'
import { PageHeader } from '../../components/PageHeader'
import { RegionSelector, regionLabel, useRegions } from '../../features/regions'
import { DeploymentProgress } from '../../features/service/DeploymentProgress'
import { ENV_KEY } from '../../features/service/EnvTab'
import { EnvEditor, type EnvRow } from '../../features/service/EnvEditor'
import { ApiError, get, post } from '../../services/api'
import { quotaValue } from '../../services/format'
import type { Deployment, GitHubInstallation, GitHubRepo, GitHubStatus, OverridableField, Plan, Project, Runtime, Service } from '../../types/api'
import { DetectionSummary, FieldHint, InspectionNotes } from '../../features/buildConfig'
import { RUNTIMES, rootOptions, runtimeLabel, suggestedValue, useInspection } from '../../features/buildConfigModel'
import { usePageMeta } from '../../lib/usePageMeta'
import { selectionLabel } from '../../features/github/GitHubConnections'

function repoDescription(r: GitHubRepo): string {
  const parts = [r.visibility ? r.visibility[0].toUpperCase() + r.visibility.slice(1) : r.private ? 'Private' : 'Public',
    r.default_branch]
  if (r.archived) parts.push('archived')
  if (r.updated_at) parts.push(`updated ${new Date(r.updated_at).toLocaleDateString()}`)
  return parts.join(' · ')
}

function repoErrorTitle(e: unknown): string {
  const code = e instanceof ApiError ? e.status : 0
  if (code === 429) return 'GitHub rate limit reached'
  if (code === 410) return 'GitHub access was revoked'
  if (code === 403) return 'GitHub refused access'
  return 'Could not load repositories from GitHub'
}

interface Inspect { clone_url: string; repo_full_name: string; default_branch: string | null; branches: { name: string; sha: string }[] }
interface Config {
  name: string; runtime: Runtime; region: string; root_directory: string; build_command: string; start_command: string
  publish_directory: string; dockerfile_path: string; port: string; health_check_path: string; instance_type: string
}

const COMPILED: Runtime[] = ['go', 'rust', 'java']
const FIELDS: OverridableField[] = ['runtime', 'root_directory', 'build_command', 'start_command', 'publish_directory', 'port']

const SHA_RE = /^[0-9a-f]{7,40}$/

export function configErrors(c: Config, env: EnvRow[]): Record<string, string> {
  const e: Record<string, string> = {}
  if (!c.name.trim()) e.name = 'Required'
  const port = Number(c.port)
  if (!Number.isInteger(port) || port < 1 || port > 65535) e.port = 'Enter a port between 1 and 65535'
  if (!c.health_check_path.startsWith('/')) e.health_check_path = 'Must start with /'
  for (const f of ['build_command', 'start_command'] as const) if (c[f].includes('\n')) e[f] = 'Single line'
  for (const f of ['root_directory', 'publish_directory'] as const) if (c[f].split('/').includes('..')) e[f] = 'Must stay inside the repository'
  if (COMPILED.includes(c.runtime) && !c.start_command.trim()) e.start_command = `Required for ${runtimeLabel(c.runtime)}`
  const keys = new Set<string>()
  env.forEach((r, i) => {
    if (!r.key && !r.value) return
    if (!ENV_KEY.test(r.key)) e[`env.${i}`] = 'Invalid key'
    else if (keys.has(r.key)) e[`env.${i}`] = 'Duplicate key'
    keys.add(r.key)
  })
  return e
}

function SourceStep({ value, onChange }: {
  value: SourceState; onChange: (s: SourceState) => void
}) {
  const orgId = useOrgId()
  const status = useQuery({ queryKey: ['github-status', orgId], queryFn: () => get<GitHubStatus>(`/api/github/status?org_id=${orgId}`) })
  const installs = useQuery({ queryKey: ['installations', orgId], enabled: !!status.data?.configured,
    queryFn: () => get<GitHubInstallation[]>(`/api/orgs/${orgId}/github/installations`) })
  const repos = useQuery({ queryKey: ['repos', value.installationId], enabled: !!value.installationId, retry: false,
    queryFn: () => get<GitHubRepo[]>(`/api/github/installations/${value.installationId}/repos`) })
  const account = installs.data?.find((i) => i.id === value.installationId)
  // One connected account: select it so the repository list shows straight away.
  useEffect(() => {
    if (!value.installationId && installs.data?.length === 1 && !installs.data[0].suspended) {
      onChange({ ...value, installationId: installs.data[0].id, repo: '', branch: '', commit: '' })
    }
  }, [installs.data, value, onChange])
  const branches = useQuery({ queryKey: ['branches', value.installationId, value.repo], enabled: !!value.installationId && !!value.repo,
    queryFn: () => get<string[]>(`/api/github/installations/${value.installationId}/branches?repo=${value.repo}`) })
  const commits = useQuery({ queryKey: ['commits', value.installationId, value.repo, value.branch],
    enabled: !!value.installationId && !!value.repo && !!value.branch,
    queryFn: () => get<{ sha: string; message: string }[]>(
      `/api/github/installations/${value.installationId}/commits?repo=${value.repo}&branch=${encodeURIComponent(value.branch)}`) })
  const inspect = useMutation({
    mutationFn: () => get<Inspect>(`/api/git/inspect?url=${encodeURIComponent(value.repoUrl)}`),
    onSuccess: (r) => onChange({ ...value, inspected: r, branch: r.default_branch ?? r.branches[0]?.name ?? 'main' }),
  })
  const set = (patch: Partial<SourceState>) => onChange({ ...value, ...patch })

  return (
    <VStack gap={4}>
      <TabList value={value.type} onChange={(t) => set({ type: t as SourceState['type'], branch: '', commit: '' })} hasDivider>
        <Tab value="github_app" label="GitHub" />
        <Tab value="public_git" label="Public Git URL" />
      </TabList>
      {value.type === 'github_app' ? (
        status.isLoading ? <Text color="secondary">Checking GitHub integration…</Text> : !status.data?.configured ? (
          <Banner status="warning" title="GitHub is not connected on this Rover installation"
            description={`An administrator needs to create a GitHub App and set: ${status.data?.missing.join(', ')}. You can deploy any public repository with a Git URL in the meantime.`}
            endContent={<Button label="Use a public Git URL" size="sm" onClick={() => set({ type: 'public_git' })} />} />
        ) : installs.error ? (
          <Banner status="error" title="Could not load your GitHub connections"
            description={installs.error instanceof ApiError ? installs.error.message : undefined} />
        ) : installs.data && installs.data.length === 0 ? (
          <Card>
            <VStack gap={3}>
              <Heading level={3}>Connect GitHub</Heading>
              <Text>
                Install the Rover GitHub App on your personal account or a GitHub organization and choose all repositories
                or only the ones Rover may build. Rover gets read-only access to code and posts deploy status on commits.
              </Text>
              {status.data.install_url ? <HStack><Button label="Connect GitHub" variant="primary" href={status.data.install_url} /></HStack> : null}
              <Text type="supporting">Public repositories can also be deployed without connecting, from the Public Git URL tab.</Text>
            </VStack>
          </Card>
        ) : (
          <VStack gap={3}>
            <Selector label="GitHub account" value={value.installationId || undefined} width="100%" isLoading={installs.isLoading}
              options={(installs.data ?? []).map((i) => ({ value: i.id, label: i.account_login,
                description: `${i.account_type === 'Organization' ? 'Organization' : 'Personal'} · ${i.suspended ? 'suspended on GitHub' : selectionLabel(i)}` }))}
              onChange={(v) => set({ installationId: v ?? '', repo: '', branch: '', commit: '' })} />
            {account?.suspended ? (
              <Banner status="warning" title={`The Rover app is suspended on ${account.account_login}`}
                description="Unsuspend it in GitHub to list and deploy its repositories."
                endContent={account.manage_url ? <Button label="Open GitHub" size="sm" href={account.manage_url} target="_blank" /> : undefined} />
            ) : value.installationId && repos.error ? (
              <Banner status="error" title={repoErrorTitle(repos.error)}
                description={repos.error instanceof ApiError ? repos.error.message : 'Try again in a moment.'}
                endContent={(repos.error instanceof ApiError && repos.error.status === 410 && status.data.install_url)
                  ? <Button label="Connect again" size="sm" href={status.data.install_url} />
                  : <Button label="Retry" size="sm" onClick={() => repos.refetch()} />} />
            ) : value.installationId ? (
              <VStack gap={2}>
                <HStack gap={2} vAlign="end">
                  <Selector label="Repository" hasSearch value={value.repo || undefined} width="100%" isLoading={repos.isLoading}
                    emptyText={`No repositories are shared with Rover from ${account?.account_login ?? 'this account'}`}
                    options={(repos.data ?? []).map((r) => ({ value: r.full_name, label: r.full_name, description: repoDescription(r) }))}
                    onChange={(v) => {
                      const r = repos.data?.find((x) => x.full_name === v)
                      set({ repo: v ?? '', branch: r?.default_branch ?? '', commit: '' })
                    }} />
                  <Button label="Refresh" variant="ghost" isLoading={repos.isFetching && !repos.isLoading} onClick={() => repos.refetch()} />
                </HStack>
                {repos.data && repos.data.length === 0 ? (
                  <Banner status="info" title="No repositories granted yet"
                    description={`Choose which ${account?.account_login ?? 'account'} repositories Rover may read on GitHub, then press Refresh.`}
                    endContent={account?.manage_url ? <Button label="Configure on GitHub" size="sm" href={account.manage_url} target="_blank" /> : undefined} />
                ) : (
                  <Text type="supporting">
                    Missing a repository? {account?.manage_url ? <Link href={account.manage_url} target="_blank">Grant access on GitHub</Link> : 'Grant access on GitHub'}
                    {status.data.install_url ? <> or <Link href={status.data.install_url}>connect another account</Link></> : null}, then press Refresh.
                  </Text>
                )}
              </VStack>
            ) : null}
            {value.repo ? (
              <Selector label="Branch" hasSearch value={value.branch || undefined} width="100%" isLoading={branches.isLoading}
                options={(branches.data ?? []).map((b) => ({ value: b, label: b }))}
                onChange={(v) => set({ branch: v ?? '', commit: '' })} />
            ) : null}
            {value.branch ? (
              <Selector label="Commit" value={value.commit || 'latest'} width="100%" isLoading={commits.isLoading}
                options={[{ value: 'latest', label: 'Latest commit on branch' },
                  ...(commits.data ?? []).map((c) => ({ value: c.sha, label: `${c.sha.slice(0, 7)} ${c.message}` }))]}
                onChange={(v) => set({ commit: v === 'latest' ? '' : (v ?? '') })} />
            ) : null}
          </VStack>
        )
      ) : (
        <VStack gap={3}>
          <HStack gap={3} vAlign="end" wrap="wrap">
            <TextInput label="Repository URL" placeholder="https://github.com/owner/repo" value={value.repoUrl} width="100%"
              onChange={(v) => set({ repoUrl: v, inspected: null })} onEnter={() => value.repoUrl && inspect.mutate()}
              description="Public HTTPS repositories on an allowed Git host" />
            <Button label="Check repository" isLoading={inspect.isPending} isDisabled={!value.repoUrl} onClick={() => inspect.mutate()} />
          </HStack>
          {inspect.error ? <Banner status="error" title={(inspect.error as Error).message} /> : null}
          {value.inspected ? (
            <>
              <Selector label="Branch" hasSearch value={value.branch || undefined} width="100%"
                options={value.inspected.branches.map((b) => ({ value: b.name, label: b.name, description: b.sha.slice(0, 7) }))}
                onChange={(v) => set({ branch: v ?? '' })} />
              <TextInput label="Commit SHA" isOptional value={value.commit} width="100%" placeholder="Latest commit on branch"
                onChange={(v) => set({ commit: v.trim().toLowerCase() })}
                status={value.commit && !SHA_RE.test(value.commit) ? { type: 'error', message: 'Enter 7–40 hex characters' } : undefined} />
            </>
          ) : null}
        </VStack>
      )}
    </VStack>
  )
}

interface SourceState {
  type: 'github_app' | 'public_git'
  repoUrl: string
  inspected: Inspect | null
  installationId: string
  repo: string
  branch: string
  commit: string
}

function sourceReady(s: SourceState): boolean {
  if (s.commit && !SHA_RE.test(s.commit)) return false
  return s.type === 'public_git' ? !!s.inspected && !!s.branch : !!s.installationId && !!s.repo && !!s.branch
}

function repoName(s: SourceState): string {
  return s.type === 'public_git' ? (s.inspected?.repo_full_name ?? '') : s.repo
}

export function NewServicePage() {
  usePageMeta('New service')
  const [params] = useSearchParams()
  const orgId = useOrgId()
  const { me } = useSession()
  const qc = useQueryClient()
  const [step, setStep] = useState(0)
  const [projectId, setProjectId] = useState(params.get('project') ?? '')
  const [source, setSource] = useState<SourceState>({ type: 'github_app', repoUrl: '', inspected: null, installationId: '',
    repo: '', branch: '', commit: '' })
  // What the user entered. The form shows `config`: entered values for touched fields, suggestions for the rest.
  const [raw, setConfig] = useState<Config>({ name: '', runtime: 'auto', region: '', root_directory: '',
    build_command: '', start_command: '', publish_directory: '', dockerfile_path: 'Dockerfile', port: '10000',
    health_check_path: '/', instance_type: 'free' })
  const [env, setEnv] = useState<EnvRow[]>([{ key: '', value: '', is_secret: true }])
  const [serviceType, setServiceType] = useState<'web_service' | 'static_site'>(
    params.get('type') === 'static_site' ? 'static_site' : 'web_service')
  const [created, setCreated] = useState<{ service: Service; deployment: Deployment } | null>(null)
  // Fields the user edited by hand. Suggestions never overwrite these; the user can take a suggestion explicitly.
  const [touched, setTouched] = useState<OverridableField[]>([])
  const [customRoot, setCustomRoot] = useState(false)
  const projects = useQuery({ queryKey: ['projects', orgId], queryFn: () => get<Project[]>(`/api/orgs/${orgId}/projects`) })
  const plans = useQuery({ queryKey: ['plans'], queryFn: () => get<Plan[]>('/api/plans') })
  const createProject = useMutation({
    mutationFn: () => post<Project>(`/api/orgs/${orgId}/projects`, { name: 'My project' }),
    onSuccess: (p) => {
      setProjectId(p.id)
      void qc.invalidateQueries({ queryKey: ['projects', orgId] })
    },
  })
  const set = (patch: Partial<Config>) => setConfig((c) => ({ ...c, ...patch }))
  const edit = (field: OverridableField, patch: Partial<Config>) => {
    set(patch)
    setTouched((t) => (t.includes(field) ? t : [...t, field]))
  }

  // Inspect the repository once for its folders, then the chosen (or recommended) folder.
  const isGitHub = source.type === 'github_app'
  const repoParams = { installationId: isGitHub ? source.installationId : '', repo: source.repo, branch: source.branch, commit: source.commit }
  const base = useInspection({ ...repoParams, root: '', runtime: null })
  const root = touched.includes('root_directory') ? raw.root_directory : (base.data?.recommended_root ?? raw.root_directory)
  const isStatic = serviceType === 'static_site'
  const inspection = useInspection({ ...repoParams, root,
    runtime: isStatic ? 'static' : touched.includes('runtime') ? raw.runtime : null })
  const insp = inspection.data
  const detection = insp?.selected?.detection ?? null
  const config = useMemo<Config>(() => {
    const c = { ...raw, root_directory: root }
    if (isStatic) c.runtime = 'static'
    if (!detection?.supported) return c
    if (!isStatic && !touched.includes('runtime')) c.runtime = detection.runtime as Runtime
    if (detection.runtime !== c.runtime) return c
    for (const f of ['build_command', 'start_command', 'publish_directory'] as const) {
      if (!touched.includes(f)) c[f] = detection[f] ?? ''
    }
    if (!touched.includes('port') && (detection.runtime === 'docker' || detection.runtime === 'static')) c.port = String(detection.port)
    return c
  }, [raw, root, detection, touched, isStatic])

  const regions = useRegions()
  const region = config.region || regions.data?.default_region || ''
  const regionInfo = regions.data?.regions.find((r) => r.id === region)
  const errors = useMemo(() => configErrors(config, env), [config, env])
  const suggestion = (field: OverridableField): string | undefined => {
    if (!detection || !detection.supported) return undefined
    if (field !== 'runtime' && field !== 'root_directory' && config.runtime !== 'auto' && detection.runtime !== config.runtime) return undefined
    return suggestedValue(detection, field)
  }
  const fieldValue = (field: OverridableField) => (field === 'port' ? config.port : config[field])
  const overridden = FIELDS.filter((f) => touched.includes(f) && (suggestion(f) === undefined || fieldValue(f) !== suggestion(f)))
  // Taking a suggestion = the field is no longer the user's; the derived config shows the suggestion.
  const applySuggestion = (field: OverridableField) => setTouched((t) => t.filter((x) => x !== field))

  // A static site of a project that needs a server (e.g. Next.js without output: 'export') used to be
  // created anyway and then failed at "Preparing"; block it here like an unsupported auto runtime.
  const blockedReason = detection && !detection.supported && (config.runtime === 'auto' || isStatic)
    ? (isStatic ? 'This project cannot be a static site' : `${runtimeLabel(detection.runtime)} needs a Dockerfile`) : null
  const effectiveProject = projectId || (projects.data?.length === 1 ? projects.data[0].id : '')

  const create = useMutation({
    mutationFn: () => post<Service & { deployment: Deployment }>('/api/services', {
      project_id: effectiveProject, name: config.name.trim(), runtime: config.runtime, region,
      kind: serviceType, instance_type: config.instance_type,
      root_directory: config.root_directory, build_command: config.build_command, start_command: config.start_command,
      publish_directory: config.publish_directory, dockerfile_path: config.dockerfile_path || 'Dockerfile',
      port: Number(config.port), health_check_path: config.health_check_path,
      source: source.type === 'public_git'
        ? { type: 'public_git', repo_url: source.repoUrl, branch: source.branch }
        : { type: 'github_app', installation_id: source.installationId, repo_full_name: source.repo, branch: source.branch },
      env_vars: env.filter((r) => r.key),
      commit_sha: source.commit || null,
      overridden_fields: overridden,
      deploy_now: true,
    }),
    onSuccess: (r) => {
      setCreated({ service: r, deployment: r.deployment })
      setStep(3)
      void qc.invalidateQueries({ queryKey: ['services'] })
    },
  })

  const goConfigure = () => {
    if (!config.name) set({ name: repoName(source).split('/').pop() ?? '' })
    setStep(1)
  }
  const availablePlans = (plans.data ?? []).filter((p) => p.is_available)
  const ent = (p: Plan, key: string) => p.entitlements.find((e) => e.key === key)

  return (
    <VStack gap={6} maxWidth={880}>
      <PageHeader title="New service" description="Deploy from a Git repository. Rover inspects the code and suggests the build settings."
        breadcrumbs={[{ label: 'Services', href: '/dashboard/services' }, { label: 'New service' }]} />
      <Stepper activeStep={step} label="Create service" onStepClick={created ? undefined : (i) => i < step && setStep(i)}>
        <Step step={0} label="Source" />
        <Step step={1} label="Configure" isDisabled={!created && step < 1} />
        <Step step={2} label="Review" isDisabled={!created && step < 2} />
        <Step step={3} label="Deploy" isDisabled={!created && step < 3} />
      </Stepper>

      {!me?.user.email_verified ? (
        <Banner status="warning" title="Verify your email first" description="Rover deploys only for verified accounts." />
      ) : null}

      {step === 0 ? (
        <Card>
          <VStack gap={5}>
            <VStack gap={3}>
              <Heading level={2}>Service type</Heading>
              <Grid columns={{ minWidth: 240, max: 2 }} gap={3} role="radiogroup" aria-label="Service type">
                <SelectableCardInputContext value={{ type: 'radio', name: 'service-type', value: 'web_service' }}>
                <SelectableCard label="Web service" isSelected={serviceType === 'web_service'}
                  onChange={() => setServiceType('web_service')}>
                  <VStack gap={1}>
                    <Text weight="semibold">Web service</Text>
                    <Text type="supporting">A server that listens on $PORT: APIs, server-rendered apps. Node.js, Python, Go, Rust, Java or Docker.</Text>
                  </VStack>
                </SelectableCard>
                </SelectableCardInputContext>
                <SelectableCardInputContext value={{ type: 'radio', name: 'service-type', value: 'static_site' }}>
                <SelectableCard label="Static site" isSelected={serviceType === 'static_site'}
                  onChange={() => setServiceType('static_site')}>
                  <VStack gap={1}>
                    <Text weight="semibold">Static site</Text>
                    <Text type="supporting">Build output (HTML, CSS, JS) served by Rover with SPA routing. Vite, React, Angular, Astro…</Text>
                  </VStack>
                </SelectableCard>
                </SelectableCardInputContext>
              </Grid>
              <Text type="supporting">Background workers, cron jobs and private services are not available yet.</Text>
            </VStack>
            <Heading level={2}>Source</Heading>
            <SourceStep value={source} onChange={setSource} />
            <HStack hAlign="end"><Button label="Continue" variant="primary" isDisabled={!sourceReady(source)} onClick={goConfigure} /></HStack>
          </VStack>
        </Card>
      ) : null}

      {step === 1 ? (
        <Card>
          <VStack gap={4}>
            <Heading level={2}>Configure</Heading>
            {projects.data && projects.data.length === 0 ? (
              <Banner status="info" title="Services live in projects"
                endContent={<Button label="Create “My project”" size="sm" isLoading={createProject.isPending} onClick={() => createProject.mutate()} />} />
            ) : (
              <Selector label="Project" value={effectiveProject || undefined} width="100%"
                options={(projects.data ?? []).map((p) => ({ value: p.id, label: p.name }))} onChange={(v) => setProjectId(v ?? '')} />
            )}
            <TextInput label="Service name" value={config.name} onChange={(v) => set({ name: v })} width="100%"
              description="Also used for the generated URL" status={errors.name ? { type: 'error', message: errors.name } : undefined} />
            <RegionSelector value={region || null} onChange={(id) => set({ region: id })}
              catalog={regions.data} isLoading={regions.isLoading} />
            <Heading level={3}>Build settings</Heading>
            {isGitHub ? (
              inspection.isLoading ? <Text color="secondary">Inspecting {source.repo}…</Text>
                : inspection.error ? (
                  <Banner status="warning" title="Could not inspect the repository"
                    description={`${inspection.error instanceof ApiError ? inspection.error.message : 'Request failed'}. Enter the settings yourself, or leave them empty to detect during the build.`} />
                ) : insp ? <InspectionNotes insp={insp} /> : null
            ) : (
              <Text type="supporting">Public Git sources are inspected when the build starts. Leave fields empty to use what Rover detects.</Text>
            )}
            {insp && insp.candidates.length > 1 && !customRoot ? (
              <Selector label="Root directory" value={config.root_directory || '.'} width="100%" hasSearch
                description="The folder that contains the app this service deploys"
                options={[...rootOptions(insp), { value: '__custom', label: 'Another folder…', description: 'Type a path', disabled: false }]}
                onChange={(v) => {
                  if (v === '__custom') { setCustomRoot(true); return }
                  edit('root_directory', { root_directory: !v || v === '.' ? '' : v })
                  // A new folder gets fresh suggestions, except for fields the user typed.
                  setTouched((t) => t.filter((x) => x !== 'runtime'))
                }} />
            ) : (
              <TextInput label="Root directory" isOptional value={config.root_directory} width="100%" placeholder="Repository root"
                onChange={(v) => edit('root_directory', { root_directory: v })}
                status={errors.root_directory ? { type: 'error', message: errors.root_directory } : undefined} />
            )}
            <DetectionSummary detection={detection} error={insp?.selected?.error} />
            {isStatic && detection && !detection.supported ? (
              <Banner status="info" title="Deploy it as a Web service instead"
                description="Rover runs the app's own server (for Next.js: npm start) and suggests the commands."
                endContent={<Button label="Switch to Web service" size="sm" onClick={() => setServiceType('web_service')} />} />
            ) : null}
            {!isStatic && detection?.runtime === 'static' && !touched.includes('runtime') ? (
              <Banner status="info" title="This folder looks like a static site"
                description="It has a front-end build and no server. Static sites are served by Rover without a running process."
                endContent={<Button label="Switch to Static site" size="sm" onClick={() => setServiceType('static_site')} />} />
            ) : null}
            {isStatic ? null : <Selector label="Runtime" value={config.runtime} width="100%" options={RUNTIMES.filter((r) => r.value !== 'static')}
              onChange={(v) => edit('runtime', { runtime: (v ?? 'auto') as Runtime, port: v === 'static' ? '8080' : config.port })} />}
            <FieldHint value={config.runtime} suggestion={suggestion('runtime')} isOverride={touched.includes('runtime')}
              onUseSuggestion={() => applySuggestion('runtime')} />
            {config.runtime !== 'docker' ? (
              <TextInput label="Build command" isOptional value={config.build_command} width="100%"
                placeholder={config.runtime === 'auto' ? 'Detected during build' : 'e.g. npm ci && npm run build'}
                onChange={(v) => edit('build_command', { build_command: v })} status={errors.build_command ? { type: 'error', message: errors.build_command } : undefined} />
            ) : (
              <TextInput label="Dockerfile path" value={config.dockerfile_path} width="100%" onChange={(v) => set({ dockerfile_path: v })} />
            )}
            {config.runtime !== 'docker' ? (
              <FieldHint value={config.build_command} suggestion={suggestion('build_command')} isOverride={touched.includes('build_command')}
                onUseSuggestion={() => applySuggestion('build_command')} />
            ) : null}
            {config.runtime !== 'static' && config.runtime !== 'docker' ? (
              <>
                <TextInput label="Start command" isOptional={!COMPILED.includes(config.runtime)} value={config.start_command} width="100%"
                  placeholder={config.runtime === 'auto' ? 'Detected during build' : 'e.g. npm start'}
                  onChange={(v) => edit('start_command', { start_command: v })} status={errors.start_command ? { type: 'error', message: errors.start_command } : undefined} />
                <FieldHint value={config.start_command} suggestion={suggestion('start_command')} isOverride={touched.includes('start_command')}
                  onUseSuggestion={() => applySuggestion('start_command')} />
              </>
            ) : null}
            {config.runtime === 'static' ? (
              <>
                <TextInput label="Publish directory" isOptional value={config.publish_directory} width="100%" placeholder="e.g. dist"
                  onChange={(v) => edit('publish_directory', { publish_directory: v })} status={errors.publish_directory ? { type: 'error', message: errors.publish_directory } : undefined} />
                <FieldHint value={config.publish_directory} suggestion={suggestion('publish_directory')} isOverride={touched.includes('publish_directory')}
                  onUseSuggestion={() => applySuggestion('publish_directory')} />
              </>
            ) : null}
            <HStack gap={3} wrap="wrap">
              <TextInput label="Port" value={config.port} width={160} inputMode="numeric" isReadOnly={config.runtime === 'static'}
                description={config.runtime === 'static'
                  ? 'Fixed: Rover serves your build output on 8080. Dev-server ports like Vite 5173 are not used.'
                  : 'Rover sets $PORT to this; your server must listen on it (not a dev-server port).'}
                onChange={(v) => edit('port', { port: v })} status={errors.port ? { type: 'error', message: errors.port } : undefined} />
              <TextInput label="Health check path" value={config.health_check_path} width={240}
                onChange={(v) => set({ health_check_path: v })}
                status={errors.health_check_path ? { type: 'error', message: errors.health_check_path } : undefined} />
            </HStack>
            <Selector label="Instance type" value={config.instance_type} width="100%" isLoading={plans.isLoading}
              options={availablePlans.map((p) => {
                const ram = ent(p, 'ram_mb_per_instance')
                const cpu = ent(p, 'cpu_millicores_per_instance')
                return { value: p.slug, label: p.name,
                  description: ram && cpu ? `${quotaValue(ram.value, ram.unit)} RAM · ${quotaValue(cpu.value, cpu.unit)}` : undefined }
              })}
              onChange={(v) => set({ instance_type: v ?? 'free' })} />
            <VStack gap={2}>
              <Heading level={3}>Environment variables</Heading>
              <EnvEditor rows={env} onChange={setEnv} errors={errors} />
            </VStack>
            <HStack gap={2} hAlign="end">
              <Button label="Back" onClick={() => setStep(0)} />
              <Button label="Review" variant="primary" isDisabled={Object.keys(errors).length > 0 || !effectiveProject || !regionInfo?.available || !!blockedReason}
                onClick={() => setStep(2)} />
            </HStack>
          </VStack>
        </Card>
      ) : null}

      {step === 2 ? (
        <Card>
          <VStack gap={4}>
            <Heading level={2}>Review</Heading>
            <MetadataList label={{ position: 'start', width: 180 }}>
              <MetadataListItem label="Repository"><Text>{repoName(source)}</Text></MetadataListItem>
              <MetadataListItem label="Branch"><Code>{source.branch}</Code></MetadataListItem>
              <MetadataListItem label="Commit"><Text>{source.commit ? source.commit.slice(0, 12) : 'Latest on branch'}</Text></MetadataListItem>
              <MetadataListItem label="Runtime"><Text>{runtimeLabel(config.runtime)}</Text></MetadataListItem>
              <MetadataListItem label="Region"><Text>{regionInfo ? regionLabel(regionInfo) : region}</Text></MetadataListItem>
              <MetadataListItem label="Root directory"><Text>{config.root_directory || 'Repository root'}</Text></MetadataListItem>
              <MetadataListItem label="Build command"><Text>{config.build_command || 'Detected during build'}</Text></MetadataListItem>
              {config.runtime !== 'static' ? <MetadataListItem label="Start command"><Text>{config.start_command || 'Detected during build'}</Text></MetadataListItem> : null}
              <MetadataListItem label="Your overrides">
                <Text>{overridden.length ? overridden.map((f) => f.replace('_', ' ')).join(', ') : 'None (using Rover suggestions)'}</Text>
              </MetadataListItem>
              <MetadataListItem label="Port / health check"><Text>{config.port} · {config.health_check_path}</Text></MetadataListItem>
              <MetadataListItem label="Resources">
                <Text>{(() => {
                  const p = availablePlans.find((x) => x.slug === config.instance_type)
                  const ram = p && ent(p, 'ram_mb_per_instance')
                  const cpu = p && ent(p, 'cpu_millicores_per_instance')
                  return p && ram && cpu ? `${p.name}: ${quotaValue(ram.value, ram.unit)} RAM, ${quotaValue(cpu.value, cpu.unit)}` : config.instance_type
                })()}</Text>
              </MetadataListItem>
              <MetadataListItem label="Environment"><Text>{env.filter((r) => r.key).length} variables</Text></MetadataListItem>
            </MetadataList>
            <List density="compact">
              <ListItem label="The build runs on an isolated build worker." />
              <ListItem label="Free services may sleep after inactivity and are not always-on." />
            </List>
            {create.error ? <Banner status="error" title={create.error instanceof ApiError ? create.error.message : 'Could not create service'} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="Back" onClick={() => setStep(1)} />
              <Button label="Create and deploy" variant="primary" isLoading={create.isPending}
                isDisabled={!me?.user.email_verified || !regionInfo?.available || !!blockedReason} onClick={() => create.mutate()} />
            </HStack>
          </VStack>
        </Card>
      ) : null}

      {step === 3 && created ? (
        <Card>
          <VStack gap={4}>
            <Heading level={2}>Deploying {created.service.name}</Heading>
            <DeploymentProgress deploymentId={created.deployment.id} service={created.service} />
          </VStack>
        </Card>
      ) : null}
    </VStack>
  )
}
