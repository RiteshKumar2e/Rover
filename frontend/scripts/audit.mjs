// Full-site audit against a running preview build + API: node scripts/audit.mjs [baseUrl]
// Per route × viewport: horizontal overflow, clipped elements, <title>/description, axe WCAG A/AA,
// console errors and failed requests. Then a crawl of every internal link for 404s.
import { chromium } from 'playwright'
import { AxeBuilder } from '@axe-core/playwright'
// Throwaway users get a random password per run (override with ROVER_TEST_PASSWORD).
const TEST_PASSWORD = process.env.ROVER_TEST_PASSWORD || `Rv-${globalThis.crypto.randomUUID()}`

const BASE = process.argv[2] ?? 'http://localhost:4173'
const VIEWPORTS = [[320, 640], [375, 812], [390, 844], [768, 1024], [1024, 768], [1280, 800], [1440, 900], [1920, 1080]]
const PUBLIC = ['/', '/platform', '/platform/web-services', '/platform/frontend-apps', '/platform/deployments',
  '/platform/observability', '/platform/domains', '/platform/private-networking', '/platform/background-workers',
  '/platform/cron-jobs', '/platform/databases', '/solutions', '/solutions/startups', '/solutions/developers',
  '/solutions/teams', '/solutions/production', '/pricing', '/docs', '/docs/getting-started', '/docs/troubleshooting',
  '/quickstarts', '/templates', '/templates/fastapi', '/customers', '/security', '/about', '/contact', '/blog',
  '/changelog', '/changelog/v0-1-0', '/status', '/legal/terms', '/legal/privacy', '/login', '/register',
  '/forgot-password', '/reset-password?token=abcdefghijklmnop', '/definitely-missing']
const DASH = ['/dashboard', '/dashboard/projects', '/dashboard/services', '/dashboard/services/new',
  '/dashboard/deployments', '/dashboard/domains', '/dashboard/usage', '/dashboard/settings', '/dashboard/databases']
const AXE_AT = new Set(['375x812', '1280x800']) // axe is slow: run it at one phone and one desktop size

const browser = await chromium.launch()
const problems = []
const links = new Set()
let checks = 0

async function setupAccount(context) {
  const h = { headers: { 'X-Rover-Client': 'web' } }
  await context.request.post(BASE + '/api/auth/register', { ...h, data: { email: `audit-${Date.now()}-${Math.random()}@example.com`, password: TEST_PASSWORD, name: 'Audit' } })
  const me = await (await context.request.get(BASE + '/api/auth/session')).json()
  const org = me.me.organizations[0].id
  const project = await (await context.request.post(`${BASE}/api/orgs/${org}/projects`, { ...h, data: { name: 'Audit project' } })).json()
  const svc = await (await context.request.post(BASE + '/api/services', { ...h, data: { project_id: project.id, name: 'audit api',
    deploy_now: false, source: { type: 'public_git', repo_url: 'https://github.com/acme/api', branch: 'main' } } })).json()
  return [`/dashboard/projects/${project.id}`, `/dashboard/services/${svc.id}`, `/dashboard/services/${svc.id}?tab=logs`,
    `/dashboard/services/${svc.id}?tab=environment`, `/dashboard/services/${svc.id}?tab=domains`, `/dashboard/services/${svc.id}?tab=settings`]
}

async function audit(context, path, vp) {
  const page = await context.newPage()
  const errors = []
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text().slice(0, 120)) })
  page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) errors.push(`${r.status()} ${new URL(r.url()).pathname}`) })
  await page.goto(BASE + path, { waitUntil: 'networkidle' })
  await page.waitForTimeout(250)
  const info = await page.evaluate(() => {
    const vw = window.innerWidth
    const clipped = []
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect()
      if (r.width > 0 && r.right > vw + 1 && getComputedStyle(el).position !== 'fixed') {
        let p = el.parentElement, scrolls = false
        while (p) { const ox = getComputedStyle(p).overflowX; if (ox === 'auto' || ox === 'scroll') { scrolls = true; break } p = p.parentElement }
        if (!scrolls) clipped.push(`${el.tagName.toLowerCase()}:${Math.round(r.right)}`)
      }
    }
    return { title: document.title, desc: document.querySelector('meta[name="description"]')?.content,
      overflow: document.documentElement.scrollWidth - vw, clipped: clipped.slice(0, 3),
      links: [...document.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')),
      h1: document.querySelectorAll('h1').length }
  })
  info.links.filter((h) => h?.startsWith('/') && !h.startsWith('/api/') && !h.startsWith('//')).forEach((h) => links.add(h.split('#')[0]))
  const key = `${vp[0]}x${vp[1]}`
  const flags = []
  if (info.overflow > 0) flags.push(`overflow ${info.overflow}px`)
  if (info.clipped.length) flags.push(`clipped ${info.clipped.join(' ')}`)
  if (!info.desc) flags.push('no description')
  if (info.h1 !== 1 && !path.startsWith('/dashboard')) flags.push(`${info.h1} h1`)
  if (errors.length) flags.push(`errors: ${[...new Set(errors)].join(' | ')}`)
  if (AXE_AT.has(key)) {
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag22aa']).analyze()
    if (axe.violations.length) flags.push(`axe: ${axe.violations.map((v) => `${v.id}(${v.nodes.length})`).join(' ')}`)
  }
  checks++
  if (flags.length) problems.push(`${key.padEnd(9)} ${path.padEnd(42)} ${flags.join(' ; ')}`)
  await page.close()
  return info.title
}

const titles = new Map()
for (const vp of VIEWPORTS) {
  const context = await browser.newContext({ viewport: { width: vp[0], height: vp[1] }, isMobile: vp[0] < 768, hasTouch: vp[0] < 768 })
  for (const p of PUBLIC) titles.set(p, await audit(context, p, vp))
  const extra = await setupAccount(context)
  for (const p of [...DASH, ...extra]) titles.set(p.replace(/[a-f0-9]{32}/g, ':id'), await audit(context, p, vp))
  await context.close()
}

const ctx = await browser.newContext()
const broken = []
for (const href of links) {
  if (href.startsWith('/dashboard')) continue
  const page = await ctx.newPage()
  await page.goto(BASE + href, { waitUntil: 'networkidle' })
  if (await page.getByText('Page not found').count()) broken.push(href)
  await page.close()
}
await browser.close()

const dupTitles = [...titles.entries()].filter(([, t], _i, arr) => arr.filter(([, x]) => x === t).length > 1 && !t.includes('Service') && !t.includes('Project'))
console.log(`checks: ${checks} (${PUBLIC.length + DASH.length + 6} routes x ${VIEWPORTS.length} viewports)`)
console.log(problems.length ? problems.join('\n') : 'no layout, metadata, console, network or axe problems')
console.log('duplicate titles:', dupTitles.length ? dupTitles.map(([p, t]) => `${p}="${t}"`).join(', ') : 'none')
console.log(`internal links: ${links.size}, broken: ${broken.length ? broken.join(', ') : 'none'}`)
