/** Real releases of this codebase. Add an entry when something user-visible ships. */
export interface ChangelogEntry {
  slug: string; version: string; date: string; title: string; summary: string; tags: string[]
  sections: { title: string; items: string[] }[]
}

export const CHANGELOG: ChangelogEntry[] = [
  { slug: 'v0-4-0', version: 'v0.4.0', date: '2026-12-04', title: 'Server-only deployments',
    tags: ['Changed'],
    summary: 'Static site hosting is gone: every service is a managed server process. Front-end builds run on Rover’s Node.js server, Next.js on next start.',
    sections: [
      { title: 'Changed', items: ['React, Vite, Vue, Angular, Astro and plain HTML run as Node.js web services with SPA routing, caching headers and gzip', 'Next.js always runs with next start; output: “export” is no longer required', 'Existing static sites became web services with their settings, domains, variables and history kept; redeploy them to run on the new runtime'] },
    ] },
  { slug: 'v0-3-0', version: 'v0.3.0', date: '2026-11-30', title: 'Website, documentation and account security',
    tags: ['New', 'Improved'],
    summary: 'A full public website and documentation, password visibility controls, change password, and a contact form.',
    sections: [
      { title: 'New', items: ['Product pages for every platform area with honest availability labels', 'Documentation with search, sidebar, table of contents and previous/next navigation', 'Templates and quickstarts', 'Change password from Settings (signs out other devices)', 'Sign in with GitHub or Google (when configured)', 'Light, dark and system theme choices in the account menu', 'Contact form with spam protection', 'Security, about, solutions, customers and changelog pages'] },
      { title: 'Improved', items: ['Show/hide control on every password and secret field', 'One password policy shared by sign-up, reset and change, with live requirements', 'Signed-out visitors no longer trigger failed requests; expired sessions return to sign-in', 'Timestamps are always sent in UTC with an offset, so times show correctly in every timezone', 'A friendly error page with reload when a page fails to load'] },
    ] },
  { slug: 'v0-2-0', version: 'v0.2.0', date: '2026-11-30', title: 'Launch readiness',
    tags: ['Improved'],
    summary: 'Mobile layouts, accessibility, SEO metadata, legal pages, cookie consent and HTTPS enforcement.',
    sections: [
      { title: 'Improved', items: ['Responsive dashboard navigation for phones', 'Per-page titles, descriptions, Open Graph image, sitemap and robots.txt', 'Terms of Service and Privacy Policy', 'Cookie notice; analytics only after consent', 'HTTPS redirect and HSTS; Traefik redirects customer apps to HTTPS', 'Honeypot and optional Turnstile on sign-up and password reset'] },
    ] },
  { slug: 'v0-1-0', version: 'v0.1.0', date: '2026-11-30', title: 'First release of the Rover platform',
    tags: ['New'],
    summary: 'Deploy web services and static sites from Git with isolated builds, hardened containers, live logs and plan quotas.',
    sections: [
      { title: 'New', items: ['Accounts with email verification and password reset', 'Projects and services; deploy from a public Git URL or the GitHub App', 'Runtime detection for Node.js, Python, Docker and static sites', 'Deploy state machine with history, cancel, redeploy and rollback', 'Hardened containers with per-service networks and health-checked switches', 'Build, deploy and runtime logs streamed live; CPU, memory and health metrics', 'Custom domains with DNS verification', 'Configurable plans, usage metering and quota enforcement'] },
    ] },
]

export const changelogBySlug = (slug: string) => CHANGELOG.find((e) => e.slug === slug)

/** Blog posts. Empty until real articles are written: none are invented. */
export const POSTS: { slug: string; title: string; date: string; summary: string }[] = []
