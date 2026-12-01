// node scripts/ui-shots.mjs <outDir> [baseUrl]
// Screenshots of the dashboard and public site against a THROWAWAY backend (never the real one).
// Signs in as the seeded demo user, captures desktop + phone, and reports console errors and failed API calls.
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
// Password of the seeded demo user, from the environment (never stored in the repository).
const TEST_PASSWORD = process.env.ROVER_DEMO_PASSWORD
if (!TEST_PASSWORD) throw new Error('Set ROVER_DEMO_PASSWORD to the seeded demo user password')

const out = process.argv[2]
const B = process.argv[3] ?? 'http://127.0.0.1:5199'
if (B.includes(':5173') || B.includes(':8000')) throw new Error('Refusing to run against the real dev stack')
mkdirSync(out, { recursive: true })

const b = await chromium.launch()
const problems = []
const sizes = [['desktop', { width: 1440, height: 900 }], ['mobile', { width: 375, height: 812 }]]
for (const [name, vp] of sizes) {
  const ctx = await b.newContext({ viewport: vp, isMobile: name === 'mobile', hasTouch: name === 'mobile' })
  const login = await ctx.request.post(`${B}/api/auth/login`, {
    headers: { 'X-Rover-Client': 'web' }, data: { email: 'demo@example.com', password: TEST_PASSWORD } })
  if (!login.ok()) throw new Error(`login failed ${login.status()}`)
  const services = await (await ctx.request.get(`${B}/api/orgs/${(await (await ctx.request.get(`${B}/api/auth/me`)).json()).organizations[0].id}/services`)).json()
  const api = services.find((s) => s.name === 'storefront-api')
  const pages = [
    '/dashboard', '/dashboard/projects', '/dashboard/services', `/dashboard/services/${api.id}`,
    `/dashboard/services/${api.id}?tab=events`, `/dashboard/services/${api.id}?tab=deploys`,
    `/dashboard/services/${api.id}?tab=logs`, `/dashboard/services/${api.id}?tab=metrics`,
    `/dashboard/services/${api.id}?tab=environment`, `/dashboard/services/${api.id}?tab=settings`,
    '/dashboard/services/new', '/dashboard/deployments', '/dashboard/domains', '/dashboard/usage',
    '/dashboard/settings', '/dashboard/integrations', '/dashboard/notifications',
    '/', '/pricing', '/platform', '/login', '/docs',
  ]
  for (const p of pages) {
    const page = await ctx.newPage()
    page.on('console', (m) => { if (m.type() === 'error') problems.push(`${name} ${p} console: ${m.text().slice(0, 160)}`) })
    page.on('response', (r) => { if (r.url().includes('/api/') && r.status() >= 500) problems.push(`${name} ${p} ${r.status()} ${r.url()}`) })
    await page.goto(B + p, { waitUntil: 'networkidle' })
    const consent = page.getByRole('button', { name: 'Got it' })
    if (await consent.count()) await consent.first().click()
    await page.waitForTimeout(400)
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (overflow > 1) problems.push(`${name} ${p} horizontal overflow ${overflow}px`)
    const file = p.replace(/[^a-z0-9]+/gi, '_').replace(/_[0-9a-f]{32}/, '_svc') || 'home'
    await page.screenshot({ path: `${out}/${name}${file}.png`, fullPage: name === 'desktop' })
    await page.close()
  }
  await ctx.close()
}
await b.close()
console.log(problems.length ? problems.join('\n') : 'no console errors, 5xx or overflow')
