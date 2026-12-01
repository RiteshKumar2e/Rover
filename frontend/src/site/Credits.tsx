/** "Built by" band in the site footer: the author and round links to their profiles. */
import type { ReactElement } from 'react'
type Profile = { key: string; label: string; detail: string; href: string; icon: ReactElement }

const GitHubGlyph = (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 .5a11.5 11.5 0 0 0-3.64 22.41c.58.1.79-.25.79-.56v-2c-3.2.7-3.88-1.37-3.88-1.37-.52-1.33-1.28-1.69-1.28-1.69-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.19-3.1-.12-.29-.52-1.46.11-3.04 0 0 .97-.31 3.17 1.18a11 11 0 0 1 5.77 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.58.23 2.75.11 3.04.74.81 1.19 1.84 1.19 3.1 0 4.42-2.7 5.39-5.26 5.68.41.36.78 1.06.78 2.14v3.17c0 .31.21.67.8.56A11.5 11.5 0 0 0 12 .5Z" /></svg>
)
const LinkedInGlyph = (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4.98 3.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5ZM3 9.75h4v11.5H3V9.75Zm6.5 0h3.83v1.57h.06c.53-1 1.84-2.07 3.79-2.07 4.05 0 4.8 2.67 4.8 6.13v5.87h-4v-5.2c0-1.24-.02-2.84-1.73-2.84-1.73 0-2 1.35-2 2.75v5.29h-4V9.75Z" /></svg>
)
const GlobeGlyph = (
  <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3Z" /></svg>
)
const MailGlyph = (
  <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="5" width="18" height="14" rx="2.5" /><path d="m4 7 8 6 8-6" /></svg>
)

const PROFILES: Profile[] = [
  { key: 'github', label: 'GitHub', detail: 'RiteshKumar2e', href: 'https://github.com/RiteshKumar2e', icon: GitHubGlyph },
  { key: 'linkedin', label: 'LinkedIn', detail: 'riteshkumar-tech', href: 'https://www.linkedin.com/in/riteshkumar-tech/', icon: LinkedInGlyph },
  { key: 'web', label: 'Portfolio', detail: 'riteshkr.info', href: 'https://riteshkr.info/', icon: GlobeGlyph },
  { key: 'mail', label: 'Email', detail: 'riteshkumar90359@gmail.com', href: 'mailto:riteshkumar90359@gmail.com', icon: MailGlyph },
]

export function Credits() {
  return (
    <div className="credits">
      <div className="credits__inner">
        <p className="credits__by">
          <span className="credits__eyebrow">Built by</span>
          <a className="credits__name" href="https://riteshkr.info/" target="_blank" rel="noopener noreferrer">Ritesh Kumar</a>
        </p>
        <ul className="credits__links" aria-label="Ritesh Kumar online">
          {PROFILES.map((p) => (
            <li key={p.key}>
              <a className={`credit credit--${p.key}`} href={p.href}
                {...(p.key === 'mail' ? {} : { target: '_blank', rel: 'noopener noreferrer' })}
                aria-label={`${p.label}: ${p.detail}`} title={p.detail}>
                {p.icon}
              </a>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
