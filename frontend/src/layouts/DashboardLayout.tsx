import { useEffect, useRef, useState } from 'react'
import { poll } from '../services/polling'
import { AssistantLauncher } from '../features/assistant/AssistantLauncher'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, Bell, BookOpen, FolderKanban, Gauge, Globe, Inbox, LayoutDashboard, MapPin, ScrollText, Monitor, Moon, Plug, Plus, Rocket, Server, Settings,
  Sun, UserRound, Users,
} from 'lucide-react'
import { AppShell } from '@astryxdesign/core/AppShell'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Center } from '@astryxdesign/core/Center'
import {
  DropdownMenu, DropdownMenuDivider, DropdownMenuGroup, DropdownMenuItem, DropdownMenuRadioGroup, DropdownMenuRadioItem,
} from '@astryxdesign/core/DropdownMenu'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { List, ListItem } from '@astryxdesign/core/List'
import { Popover } from '@astryxdesign/core/Popover'
import { Selector } from '@astryxdesign/core/Selector'
import { SideNav, SideNavItem, SideNavSection } from '@astryxdesign/core/SideNav'
import { Spinner } from '@astryxdesign/core/Spinner'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { TopNav, TopNavHeading } from '@astryxdesign/core/TopNav'
import { VStack } from '@astryxdesign/core/VStack'
import { useOrgId, useSession } from '../app/session'
import { isSigningOut } from '../app/sessionNotice'
import { OtpDialog } from '../features/auth/OtpDialog'
import { useThemeMode, type ThemeMode } from '../app/themeMode'
import { useIsNarrow } from '../lib/useIsNarrow'
import { ConsentBanner } from '../features/consent'
import { RoverMark } from '../components/RoverLogo'
import { del, get, post } from '../services/api'
import type { Notification, Project } from '../types/api'

type NavItem = { label: string; href: string; icon: typeof LayoutDashboard; exact?: boolean }

// Only sections that work. Planned products (databases, workers, cron) are not listed.
const NAV: { title: string; items: NavItem[]; adminOnly?: boolean }[] = [
  { title: 'Workspace', items: [
    { label: 'Overview', href: '/dashboard', icon: LayoutDashboard, exact: true },
    { label: 'Projects', href: '/dashboard/projects', icon: FolderKanban },
    { label: 'Services', href: '/dashboard/services', icon: Server },
  ] },
  { title: 'Infrastructure', items: [
    { label: 'Deployments', href: '/dashboard/deployments', icon: Rocket },
    { label: 'Domains', href: '/dashboard/domains', icon: Globe },
    { label: 'Usage', href: '/dashboard/usage', icon: Gauge },
  ] },
  { title: 'Account', items: [
    { label: 'Integrations', href: '/dashboard/integrations', icon: Plug },
    { label: 'Notifications', href: '/dashboard/notifications', icon: Bell },
    { label: 'Settings', href: '/dashboard/settings', icon: Settings },
  ] },
  { title: 'Administration', adminOnly: true, items: [
    { label: 'Users', href: '/dashboard/admin/users', icon: Users },
    { label: 'Messages', href: '/dashboard/admin/messages', icon: Inbox },
    { label: 'Audit log', href: '/dashboard/admin/audit', icon: ScrollText },
    { label: 'Infrastructure', href: '/dashboard/infrastructure', icon: Activity },
    { label: 'Regions', href: '/dashboard/admin/regions', icon: MapPin },
  ] },
]

function Sidebar() {
  const { pathname } = useLocation()
  const { me } = useSession()
  return (
    <SideNav collapsible>
      {NAV.filter((g) => !g.adminOnly || me?.user.is_admin).map((group) => (
        <SideNavSection key={group.title} title={group.title}>
          {group.items.map((item) => (
            <SideNavItem
              key={item.href}
              label={item.label}
              href={item.href}
              icon={<Icon icon={item.icon} />}
              isSelected={item.exact ? pathname === item.href : pathname.startsWith(item.href)}
            />
          ))}
        </SideNavSection>
      ))}
    </SideNav>
  )
}

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

function SearchBox({ fullWidth = false }: { fullWidth?: boolean }) {
  const anchor = useRef<HTMLElement>(null)
  const orgId = useOrgId()
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const term = useDebounced(q.trim())

  useEffect(() => {
    if (fullWidth) return
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        const input = anchor.current?.querySelector('input')
        input?.focus()
        input?.select()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [fullWidth])

  const results = useQuery({
    queryKey: ['search', orgId, term],
    queryFn: () => get<{ services: { id: string; name: string; status: string }[];
      deployments: { id: string; service_id: string; status: string; commit_sha: string | null }[] }>(
      `/api/orgs/${orgId}/search?q=${encodeURIComponent(term)}`),
    enabled: term.length > 0 && !!orgId,
  })
  const go = (path: string) => {
    setQ('')
    navigate(path)
  }
  const data = results.data
  const empty = data && data.services.length === 0 && data.deployments.length === 0
  // Sibling mode: the anchor is a text input, not a button, so the popover is positioned
  // against it via anchorRef instead of wrapping it.
  return (
    <VStack ref={anchor} width={fullWidth ? '100%' : 240}>
      <TextInput
        label="Search"
        isLabelHidden
        placeholder={fullWidth ? 'Search services, deploys…' : 'Search  ·  Ctrl K'}
        value={q}
        onChange={setQ}
        startIcon="search"
        size="sm"
        width="100%"
      />
    <Popover
      anchorRef={anchor as React.RefObject<HTMLElement>}
      isOpen={term.length > 0}
      onOpenChange={(open) => !open && setQ('')}
      placement="below"
      width={320}
      label="Search results"
      hasAutoFocus={false}
      isModal={false}
      content={
        results.isLoading ? <Spinner size="sm" label="Searching" /> : empty ? (
          <Text color="secondary">No services or deployments match “{term}”.</Text>
        ) : (
          <List density="compact">
            {data?.services.map((s) => (
              <ListItem key={s.id} label={s.name} description={`Service · ${s.status}`}
                onClick={() => go(`/dashboard/services/${s.id}`)} />
            ))}
            {data?.deployments.map((d) => (
              <ListItem key={d.id} label={`Deployment ${d.id.slice(0, 8)}`}
                description={`${d.status}${d.commit_sha ? ' · ' + d.commit_sha.slice(0, 7) : ''}`}
                onClick={() => go(`/dashboard/services/${d.service_id}?tab=deployments`)} />
            ))}
          </List>
        )
      }
    />
    </VStack>
  )
}

function Notifications() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const list = useQuery({ queryKey: ['notifications'], queryFn: () => get<Notification[]>('/api/notifications'),
    refetchInterval: poll(30_000) })
  const readAll = useMutation({ mutationFn: () => post('/api/notifications/read-all'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })
  const clearAll = useMutation({ mutationFn: () => del('/api/notifications'),
    onSuccess: () => qc.setQueryData<Notification[]>(['notifications'], []) })
  const unread = list.data?.filter((n) => !n.read).length ?? 0
  return (
    <Popover
      label="Notifications"
      width={360}
      placement="below"
      alignment="end"
      onOpenChange={(open) => { if (!open && unread) readAll.mutate() }}
      content={
        <VStack gap={2}>
          <HStack hAlign="between" vAlign="center">
            <Text weight="semibold">Notifications</Text>
            {list.data?.length ? (
              <Button label="Clear all" variant="ghost" size="sm" isLoading={clearAll.isPending}
                onClick={() => clearAll.mutate()} />
            ) : null}
          </HStack>
          {list.data && list.data.length === 0 ? (
            <Text color="secondary">Deploy results and alerts will appear here.</Text>
          ) : (
            <List density="compact" hasDividers>
              {list.data?.map((n) => (
                <ListItem key={n.id} label={n.title} description={n.body || undefined}
                  endContent={<Timestamp value={n.created_at} format="relative_short" />}
                  onClick={n.link ? () => navigate(n.link as string) : undefined} />
              ))}
            </List>
          )}
        </VStack>
      }
    >
      <IconButton label={unread ? `Notifications (${unread} unread)` : 'Notifications'} variant="ghost"
        icon={<Icon icon={Bell} />} tooltip={unread ? `${unread} unread` : 'Notifications'} />
    </Popover>
  )
}

function ProjectSelector({ fullWidth = false }: { fullWidth?: boolean }) {
  const orgId = useOrgId()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const projects = useQuery({ queryKey: ['projects', orgId], queryFn: () => get<Project[]>(`/api/orgs/${orgId}/projects`),
    enabled: !!orgId })
  const current = pathname.match(/^\/dashboard\/projects\/([a-f0-9]+)/)?.[1] ?? null
  return (
    <Selector
      label="Project"
      isLabelHidden={!fullWidth}
      size="sm"
      variant={fullWidth ? undefined : 'ghost'}
      placeholder="All projects"
      width={fullWidth ? '100%' : 180}
      value={current ?? undefined}
      emptyText="No projects yet"
      options={(projects.data ?? []).map((p) => ({ value: p.id, label: p.name }))}
      onChange={(id) => id && navigate(`/dashboard/projects/${id}`)}
    />
  )
}

function UserMenu({ compact }: { compact: boolean }) {
  const { me, org, setOrgId, logout } = useSession()
  const { mode, setMode } = useThemeMode()
  const navigate = useNavigate()
  const label = me?.user.name || me?.user.email || 'Account'
  return (
    <DropdownMenu
      {...(compact
        ? { renderTrigger: (props: object) => <IconButton {...props} label={`Account menu for ${label}`} variant="ghost"
            icon={<Icon icon={UserRound} />} /> }
        : { button: { label, variant: 'ghost' as const, size: 'sm' as const } })}
      alignment="end" menuWidth={240} menuMaxHeight={640} className="user-menu">
      <DropdownMenuItem className="user-menu-email" label={me?.user.email ?? ''} description="Signed in" isDisabled />
      <DropdownMenuDivider />
      {compact && (me?.organizations.length ?? 0) > 1 ? (
        <>
          {me?.organizations.map((o) => (
            <DropdownMenuItem key={o.id} label={o.name} description={o.id === org?.id ? 'Current workspace' : 'Switch workspace'}
              onClick={() => setOrgId(o.id)} />
          ))}
          <DropdownMenuDivider />
        </>
      ) : null}
      {compact ? <DropdownMenuItem label="Documentation" href="/docs" /> : null}
      <DropdownMenuItem label="Account settings" onClick={() => navigate('/dashboard/settings')} />
      <DropdownMenuGroup title="Theme">
        <DropdownMenuRadioGroup label="Theme" value={mode} onChange={(v) => setMode(v as ThemeMode)} hasCloseOnSelect={false}>
          <DropdownMenuRadioItem value="light" label="Light" icon={<Icon icon={Sun} />} />
          <DropdownMenuRadioItem value="dark" label="Dark" icon={<Icon icon={Moon} />} />
          <DropdownMenuRadioItem value="system" label="System" description="Follow your device" icon={<Icon icon={Monitor} />} />
        </DropdownMenuRadioGroup>
      </DropdownMenuGroup>
      <DropdownMenuDivider />
      <DropdownMenuItem label="Sign out" variant="destructive"
        onClick={async () => { await logout(); navigate('/', { replace: true }) }} />
    </DropdownMenu>
  )
}

/** Workspace + project switchers and New service, shown under the top bar on narrow screens. */
function MobileContextBar() {
  const { me, org, setOrgId } = useSession()
  return (
    <VStack gap={2} paddingBlockEnd={4}>
      <HStack gap={2} vAlign="center" wrap="wrap">
        <Selector label="Workspace" size="sm" width="100%"
          value={org?.id} options={(me?.organizations ?? []).map((o) => ({ value: o.id, label: o.name }))}
          onChange={(id) => id && setOrgId(id)} />
        <ProjectSelector fullWidth />
      </HStack>
      <HStack gap={2} vAlign="center">
        <SearchBox fullWidth />
        <Button label="New service" variant="primary" size="sm" icon={<Icon icon={Plus} size="sm" />}
          href="/dashboard/services/new" />
      </HStack>
    </VStack>
  )
}

/** Each page opens at the top: the shell scrolls its content area, which the router does not reset. */
function ScrollReset() {
  const { pathname } = useLocation()
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    if (window.scrollY > 0) window.scrollTo(0, 0)
    for (let el = ref.current?.parentElement ?? null; el; el = el.parentElement) {
      const overflow = getComputedStyle(el).overflowY
      if ((overflow === 'auto' || overflow === 'scroll') && el.scrollTop > 0) el.scrollTop = 0
    }
  }, [pathname])
  return <VStack ref={ref} aria-hidden="true" />
}

function DashboardTopNav() {
  const { me, org, setOrgId } = useSession()
  const narrow = useIsNarrow()
  return (
    <TopNav
      label="Dashboard"
      heading={<TopNavHeading logo={<RoverMark />} heading="Rover" headingHref="/dashboard" />}
      startContent={narrow ? undefined :
        <HStack gap={1} vAlign="center">
          <Selector label="Workspace" isLabelHidden size="sm" variant="ghost" width={168}
            value={org?.id} options={(me?.organizations ?? []).map((o) => ({ value: o.id, label: o.name }))}
            onChange={(id) => id && setOrgId(id)} />
          <Text color="secondary">/</Text>
          <ProjectSelector />
        </HStack>
      }
      endContent={
        <HStack gap={1.5} vAlign="center">
          {narrow ? null : <SearchBox />}
          {narrow ? null : (
            <Button label="New service" variant="primary" size="sm" icon={<Icon icon={Plus} size="sm" />}
              href="/dashboard/services/new" />
          )}
          <Notifications />
          {narrow ? null : (
            <IconButton label="Documentation" variant="ghost" icon={<Icon icon={BookOpen} />} href="/docs"
              tooltip="Documentation" />
          )}
          <UserMenu compact={narrow} />
        </HStack>
      }
    />
  )
}

function VerifyBanner() {
  const { me } = useSession()
  const [open, setOpen] = useState(false)
  if (!me || me.user.email_verified) return null
  return (
    <>
      <Banner status="warning" container="section" title="Verify your email to start deploying"
        description={`Rover only builds and runs code for verified accounts. Enter the code we sent to ${me.user.email}.`}
        endContent={<Button label="Enter code" size="sm" variant="primary" onClick={() => setOpen(true)} />} />
      {open ? (
        <OtpDialog isOpen email={me.user.email} sendOnOpen onVerified={() => setOpen(false)} onClose={() => setOpen(false)} />
      ) : null}
    </>
  )
}

export function DashboardLayout() {
  const { me, isLoading, org } = useSession()
  const narrow = useIsNarrow()
  const location = useLocation()
  if (isLoading) {
    return (
      <Center height="100dvh">
        <Spinner size="lg" label="Loading Rover" />
      </Center>
    )
  }
  // A deliberate sign-out goes to the home page; an expired session goes to sign-in and comes back.
  if (!me) return <Navigate to={isSigningOut() ? '/' : `/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  if (!org) {
    return (
      <Center height="100dvh">
        <Text>Your account has no organization. Contact support.</Text>
      </Center>
    )
  }
  return (
    <AppShell topNav={<DashboardTopNav />} sideNav={<Sidebar />} banner={<VStack><ConsentBanner /><VerifyBanner /></VStack>} contentPadding={narrow ? 4 : 6}
      variant="section">
      <ScrollReset />
      {narrow ? <MobileContextBar /> : null}
      <Outlet />
      <AssistantLauncher />
    </AppShell>
  )
}

