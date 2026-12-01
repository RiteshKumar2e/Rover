import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { ArrowRight, ChevronDown, Menu, Monitor, Moon, Sun, X } from 'lucide-react'
import { useSession } from '../app/session'
import { useThemeMode, type ThemeMode } from '../app/themeMode'
import { DropdownMenu, DropdownMenuRadioGroup, DropdownMenuRadioItem } from '@astryxdesign/core/DropdownMenu'
import { Icon } from '@astryxdesign/core/Icon'
import { RoverWordmark } from '../components/RoverLogo'
import { AVAILABILITY_LABEL, DEVELOPERS, PLATFORM, RESOURCES, SOLUTIONS, type NavLink as Item } from './nav'

type MenuKey = 'platform' | 'solutions' | 'developers' | 'resources'

interface Column { title: string; items: Item[] }
interface MenuDef { key: MenuKey; label: string; columns: Column[]; feature: { title: string; text: string; href: string; cta: string } }

const byHref = (hrefs: string[]) => hrefs.map((h) => PLATFORM.find((p) => p.href === h)!).filter(Boolean)

const MENUS: MenuDef[] = [
  {
    key: 'platform', label: 'Platform',
    columns: [
      { title: 'Run', items: byHref(['/platform/web-services', '/platform/static-sites', '/platform/background-workers', '/platform/cron-jobs', '/platform/databases']) },
      { title: 'Ship & operate', items: byHref(['/platform/deployments', '/platform/observability', '/platform/domains', '/platform/private-networking']) },
    ],
    feature: { title: 'How Rover works', text: 'Control plane, build plane and runtime plane, and why they never share a machine.', href: '/platform', cta: 'Platform overview' },
  },
  {
    key: 'solutions', label: 'Solutions',
    columns: [{ title: 'By stage', items: SOLUTIONS }],
    feature: { title: 'Going to production?', text: 'Health checks, custom domains, secrets and rollbacks: the list to work through before launch.', href: '/solutions/production', cta: 'Production checklist' },
  },
  {
    key: 'developers', label: 'Developers',
    columns: [{ title: 'Build', items: DEVELOPERS.filter((d) => d.href !== '/changelog') }],
    feature: { title: 'The four-line contract', text: 'Listen on $PORT, answer a health check, keep state outside the container. Start there.', href: '/docs/getting-started', cta: 'Getting started' },
  },
  {
    key: 'resources', label: 'Resources',
    columns: [{ title: 'Company', items: [...RESOURCES, DEVELOPERS.find((d) => d.href === '/changelog')!] }],
    feature: { title: 'Honest about status', text: 'Rover is early. Every product page says what is available, partial or planned.', href: '/changelog', cta: 'Read the changelog' },
  },
]

const HOVER_OPEN_MS = 90
const HOVER_CLOSE_MS = 160

function MenuPanel({ menu, id, onNavigate }: { menu: MenuDef; id: string; onNavigate: () => void }) {
  return (
    <div className="nav-panel" id={id} role="region" aria-label={`${menu.label} menu`}>
      <div className="nav-panel__inner">
        {menu.columns.map((c) => (
          <div key={c.title} className="nav-panel__col">
            <p className="nav-panel__title">{c.title}</p>
            <ul>
              {c.items.map((it) => (
                <li key={it.href}>
                  <Link to={it.href} className="nav-item" onClick={onNavigate} data-menu-link>
                    <it.icon className="nav-item__icon" aria-hidden="true" strokeWidth={1.6} />
                    <span className="nav-item__text">
                      <span className="nav-item__title">
                        {it.title}
                        {it.availability && it.availability !== 'available'
                          ? <span className={`tag tag--${it.availability}`}>{AVAILABILITY_LABEL[it.availability]}</span> : null}
                      </span>
                      <span className="nav-item__desc">{it.description}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
        <Link to={menu.feature.href} className="nav-feature" onClick={onNavigate} data-menu-link>
          <span className="nav-feature__title">{menu.feature.title}</span>
          <span className="nav-feature__text">{menu.feature.text}</span>
          <span className="nav-feature__cta">{menu.feature.cta} <ArrowRight aria-hidden="true" size={14} /></span>
        </Link>
      </div>
    </div>
  )
}

const THEME_LABEL: Record<ThemeMode, string> = { light: 'Light', dark: 'Dark', system: 'System' }

/** Light / Dark / System menu. Same setting as the dashboard's account menu (stored per browser). */
export function ThemeToggle() {
  const { mode, setMode } = useThemeMode()
  const Glyph = mode === 'light' ? Sun : mode === 'dark' ? Moon : Monitor
  return (
    <DropdownMenu alignment="end" menuWidth={200}
      renderTrigger={(props: object) => (
        <button type="button" {...props} className="theme-trigger" aria-label={`Theme: ${THEME_LABEL[mode]}`}>
          <Glyph size={17} aria-hidden="true" /><ChevronDown size={14} aria-hidden="true" className="theme-trigger__chev" />
        </button>
      )}>
      <DropdownMenuRadioGroup label="Theme" value={mode} onChange={(v) => setMode(v as ThemeMode)}>
        <DropdownMenuRadioItem value="light" label="Light" icon={<Icon icon={Sun} />} />
        <DropdownMenuRadioItem value="dark" label="Dark" icon={<Icon icon={Moon} />} />
        <DropdownMenuRadioItem value="system" label="System" description="Follow your device" icon={<Icon icon={Monitor} />} />
      </DropdownMenuRadioGroup>
    </DropdownMenu>
  )
}

function MobileNav({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { me } = useSession()
  const [expanded, setExpanded] = useState<MenuKey | null>(null)
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    panel.current?.querySelector<HTMLElement>('button, a')?.focus()
    return () => { document.body.style.overflow = prev }
  }, [open])
  if (!open) return null
  return (
    <div className="mnav" ref={panel} id="mobile-nav" role="dialog" aria-modal="true" aria-label="Site navigation"
      onKeyDown={(e) => {
        if (e.key === 'Escape') onClose()
        if (e.key === 'Tab') {
          // Keep focus inside the open drawer.
          const f = [...(panel.current?.querySelectorAll<HTMLElement>('a, button') ?? [])]
          if (!f.length) return
          if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus() }
          else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus() }
        }
      }}>
      <div className="mnav__head">
        <Link to="/" onClick={onClose} aria-label="Rover home"><RoverWordmark /></Link>
        <div className="mnav__tools">
          <ThemeToggle />
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close navigation"><X size={20} /></button>
        </div>
      </div>
      <nav className="mnav__body" aria-label="Main">
        {MENUS.map((m) => (
          <div key={m.key} className="mnav__group">
            <button type="button" className="mnav__trigger" aria-expanded={expanded === m.key}
              onClick={() => setExpanded((x) => (x === m.key ? null : m.key))}>
              {m.label}<ChevronDown size={18} aria-hidden="true" />
            </button>
            {expanded === m.key ? (
              <ul className="mnav__list">
                {[...m.columns.flatMap((c) => c.items), { title: m.feature.cta, href: m.feature.href, description: '' } as Item].map((it) => (
                  <li key={it.href}><Link to={it.href} onClick={onClose}>{it.title}
                    {it.availability && it.availability !== 'available' ? <span className={`tag tag--${it.availability}`}>{AVAILABILITY_LABEL[it.availability]}</span> : null}
                  </Link></li>
                ))}
              </ul>
            ) : null}
          </div>
        ))}
        <Link className="mnav__link" to="/pricing" onClick={onClose}>Pricing</Link>
        <Link className="mnav__link" to="/docs" onClick={onClose}>Docs</Link>
      </nav>
      <div className="mnav__foot">
        {me ? <Link className="btn btn--primary btn--block" to="/dashboard" onClick={onClose}>Open dashboard</Link> : (
          <>
            <Link className="btn btn--secondary btn--block" to="/login" onClick={onClose}>Sign in</Link>
            <Link className="btn btn--primary btn--block" to="/register" onClick={onClose}>Get started</Link>
          </>
        )}
      </div>
    </div>
  )
}

export function SiteNav() {
  const { me } = useSession()
  const { pathname } = useLocation()
  const [open, setOpen] = useState<MenuKey | null>(null)
  const [mobile, setMobile] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const root = useRef<HTMLElement>(null)
  const triggers = useRef<Partial<Record<MenuKey, HTMLButtonElement | null>>>({})
  const timer = useRef<number | undefined>(undefined)
  const menuButton = useRef<HTMLButtonElement>(null)
  const uid = useId()
  const hoverCapable = typeof window !== 'undefined' && window.matchMedia?.('(hover: hover) and (pointer: fine)').matches

  const close = useCallback((refocus?: MenuKey) => {
    setOpen(null)
    if (refocus) triggers.current[refocus]?.focus()
  }, [])

  // Close on navigation, outside click, and Escape.
  useEffect(() => { setOpen(null); setMobile(false) }, [pathname])
  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(null) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(open) }
    document.addEventListener('pointerdown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open, close])
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 4)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  const hover = (key: MenuKey | null) => {
    if (!hoverCapable) return
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setOpen(key), key ? (open ? 0 : HOVER_OPEN_MS) : HOVER_CLOSE_MS)
  }

  const onTriggerKey = (e: ReactKeyboardEvent<HTMLButtonElement>, key: MenuKey) => {
    const keys = MENUS.map((m) => m.key)
    const i = keys.indexOf(key)
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(key)
      requestAnimationFrame(() => root.current?.querySelector<HTMLElement>(`#${CSS.escape(`${uid}-${key}`)} [data-menu-link]`)?.focus())
    } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault()
      const next = keys[(i + (e.key === 'ArrowRight' ? 1 : keys.length - 1)) % keys.length]
      triggers.current[next]?.focus()
      if (open) setOpen(next)
    }
  }

  const onPanelKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return
    const links = [...e.currentTarget.querySelectorAll<HTMLElement>('[data-menu-link]')]
    const i = links.indexOf(document.activeElement as HTMLElement)
    e.preventDefault()
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? links.length - 1
      : (i + (e.key === 'ArrowDown' ? 1 : links.length - 1)) % links.length
    links[n]?.focus()
  }

  const section = (key: MenuKey) => ({
    platform: pathname.startsWith('/platform'),
    solutions: pathname.startsWith('/solutions'),
    developers: ['/docs', '/quickstarts', '/templates'].some((p) => pathname.startsWith(p)),
    resources: ['/security', '/about', '/contact', '/status', '/changelog'].some((p) => pathname.startsWith(p)),
  })[key]

  return (
    <>
    <header className={`site-header${scrolled || open ? ' is-raised' : ''}`} ref={root}
      onMouseLeave={() => hover(null)}>
      <a className="skip-link" href="#main">Skip to content</a>
      <div className="site-header__inner">
        <Link to="/" className="site-header__brand" aria-label="Rover home"><RoverWordmark /></Link>
        <nav className="site-nav" aria-label="Main">
          <ul>
            {MENUS.map((m) => (
              <li key={m.key} onMouseEnter={() => hover(m.key)}>
                <button type="button" ref={(el) => { triggers.current[m.key] = el }}
                  className={`site-nav__trigger${section(m.key) ? ' is-current' : ''}`}
                  aria-expanded={open === m.key} aria-controls={`${uid}-${m.key}`}
                  onClick={() => setOpen((o) => (o === m.key ? null : m.key))} onKeyDown={(e) => onTriggerKey(e, m.key)}>
                  {m.label}<ChevronDown size={14} aria-hidden="true" className="site-nav__chev" />
                </button>
              </li>
            ))}
            <li onMouseEnter={() => hover(null)}>
              <NavLink to="/pricing" className={({ isActive }) => `site-nav__link${isActive ? ' is-current' : ''}`}>Pricing</NavLink>
            </li>
          </ul>
        </nav>
        <div className="site-header__actions">
          <ThemeToggle />
          {me ? <Link className="btn btn--primary btn--sm" to="/dashboard">Open dashboard</Link> : (
            <>
              <Link className="site-nav__link" to="/login">Sign in</Link>
              <Link className="btn btn--primary btn--sm" to="/register">Get started</Link>
            </>
          )}
        </div>
        <button type="button" ref={menuButton} className="icon-btn site-header__menu" aria-label="Open navigation" aria-expanded={mobile}
          aria-controls="mobile-nav" onClick={() => setMobile(true)}><Menu size={20} /></button>
      </div>
      {MENUS.map((m) => (
        <div key={m.key} hidden={open !== m.key} onKeyDown={onPanelKey} onMouseEnter={() => hover(m.key)}>
          <MenuPanel menu={m} id={`${uid}-${m.key}`} onNavigate={() => setOpen(null)} />
        </div>
      ))}
    </header>
    {/* Outside the header: its backdrop-filter would otherwise trap this fixed drawer. */}
    <MobileNav open={mobile} onClose={() => { setMobile(false); menuButton.current?.focus() }} />
    </>
  )
}
