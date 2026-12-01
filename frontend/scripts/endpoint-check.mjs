// Verifies the four previously failing endpoints from a real browser session.
import { chromium } from 'playwright'
// Throwaway users get a random password per run (override with ROVER_TEST_PASSWORD).
const TEST_PASSWORD = process.env.ROVER_TEST_PASSWORD || `Rv-${globalThis.crypto.randomUUID()}`
const B = process.argv[2] ?? 'http://127.0.0.1:5199'
const WATCH = [/\/api\/notifications$/, /\/api\/github\/status/, /\/api\/orgs\/[a-f0-9]+\/projects$/, /\/api\/orgs\/[a-f0-9]+\/overview$/]
const b = await chromium.launch()
const ctx = await b.newContext()
const page = await ctx.newPage()
const seen = new Map()
const bad = []
page.on('response', async (r) => {
  const path = new URL(r.url()).pathname + (new URL(r.url()).search ? '?…' : '')
  if (r.status() >= 400) bad.push(`${r.status()} ${path}`)
  const w = WATCH.find((re) => re.test(new URL(r.url()).pathname + new URL(r.url()).search))
  if (w && !seen.has(w.source)) {
    const headers = await r.request().allHeaders()
    seen.set(w.source, `${r.status()}  cookie=${/rover_session=/.test(headers.cookie ?? '') ? 'sent' : 'MISSING'}  ${path.replace(/[a-f0-9]{32}/, '{org_id}')}`)
  }
})
await ctx.request.post(B + '/api/auth/register', { headers: { 'X-Rover-Client': 'web' }, data: { email: `ep-${Date.now()}@example.com`, password: TEST_PASSWORD, name: 'EP' } })
await page.goto(B + '/dashboard', { waitUntil: 'networkidle' })
await page.reload({ waitUntil: 'networkidle' })
await page.goto(B + '/dashboard/settings', { waitUntil: 'networkidle' })
await page.goto(B + '/dashboard', { waitUntil: 'networkidle' })
for (const v of seen.values()) console.log(v)
console.log(`watched endpoints seen: ${seen.size}/4 | failed responses: ${bad.length ? bad.join(', ') : 'none'} | final page: ${new URL(page.url()).pathname}`)
await b.close()
