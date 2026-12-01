import { Outlet } from 'react-router-dom'
import { Link } from 'react-router-dom'
import { ConsentBanner } from '../features/consent'
import { RoverWordmark } from '../components/RoverLogo'
import { SiteNav } from '../site/SiteNav'
import { Credits } from '../site/Credits'
import { ScrollToTop } from '../site/ScrollToTop'
import { DEVELOPERS, PLATFORM, RESOURCES, SOLUTIONS } from '../site/nav'


type FLink = { label: string; href: string }

function FooterLink({ l }: { l: FLink }) {
  const external = /^(https?:|mailto:)/.test(l.href) || l.href.startsWith('/api/')
  return external
    ? <a href={l.href} {...(l.href.startsWith('http') ? { target: '_blank', rel: 'noreferrer' } : {})}>{l.label}</a>
    : <Link to={l.href}>{l.label}</Link>
}

function Footer() {
  const columns: { title: string; links: FLink[] }[] = [
    { title: 'Platform', links: PLATFORM.map((l) => ({ label: l.title, href: l.href })) },
    { title: 'Solutions', links: SOLUTIONS.map((l) => ({ label: l.title, href: l.href })) },
    { title: 'Developers', links: DEVELOPERS.map((l) => ({ label: l.title, href: l.href })) },
    { title: 'Company', links: [
      ...RESOURCES.map((l) => ({ label: l.title, href: l.href })),
      { label: 'Pricing', href: '/pricing' },
    ] },
  ]
  return (
    <footer className="site-footer">
      <div className="site-footer__inner">
        <div className="site-footer__lead">
          <Link to="/" aria-label="Rover home"><RoverWordmark /></Link>
          <p>Build, deploy and run web services and static sites from Git. Every deploy is a record you can read.</p>
          <Link className="status-link" to="/status"><span className="dot" aria-hidden="true" />System status</Link>
        </div>
        <nav className="site-footer__cols" aria-label="Footer">
          {columns.map((c) => (
            <div key={c.title}>
              <p className="site-footer__title">{c.title}</p>
              <ul>{c.links.map((l) => <li key={l.href}><FooterLink l={l} /></li>)}</ul>
            </div>
          ))}
        </nav>
      </div>
      <Credits />
      <div className="site-footer__base">
        <p>Rover is in early development. Plans and quotas shown are proposals and may change.</p>
        <ul>
          <li><Link to="/legal/terms">Terms</Link></li>
          <li><Link to="/legal/privacy">Privacy</Link></li>
          <li><Link to="/security">Security</Link></li>
        </ul>
      </div>
    </footer>
  )
}

export function PublicLayout() {
  return (
    <div className="site">
      <ConsentBanner />
      <SiteNav />
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
      <Footer />
      <ScrollToTop />
    </div>
  )
}
