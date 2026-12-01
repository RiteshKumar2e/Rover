// Auth flow check: node scripts/auth-check.mjs <base>
// Signs up, reloads, opens the dashboard, signs out via the menu, and simulates a session
// revoked elsewhere. Prints every 401 with the step that caused it.
import { chromium } from 'playwright'
// Throwaway users get a random password per run (override with ROVER_TEST_PASSWORD).
const TEST_PASSWORD = process.env.ROVER_TEST_PASSWORD || `Rv-${globalThis.crypto.randomUUID()}`
const B = process.argv[2] ?? 'http://127.0.0.1:5199'
const b = await chromium.launch()
const ctx = await b.newContext({ viewport: { width: 1280, height: 800 } })
const page = await ctx.newPage()
let step = 'setup'
const hits = []
page.on('response', (r) => { if (r.status() === 401) hits.push(`${step}: 401 ${new URL(r.url()).pathname}`) })
const report = (s) => console.log(`${s.padEnd(34)} url=${new URL(page.url()).pathname}`)

await ctx.request.post(B + '/api/auth/register', { headers: { 'X-Rover-Client': 'web' }, data: { email: `ac-${Date.now()}@example.com`, password: TEST_PASSWORD, name: 'Auth Check' } })
step = 'open dashboard'; await page.goto(B + '/dashboard', { waitUntil: 'networkidle' }); report(step)
step = 'browser refresh'; await page.reload({ waitUntil: 'networkidle' }); report(step)
step = 'sign out via menu'
await page.getByRole('button', { name: 'Auth Check' }).click()
await page.getByRole('menuitem', { name: 'Sign out' }).click()
await page.waitForTimeout(2500); report(step)

await ctx.request.post(B + '/api/auth/login', { headers: { 'X-Rover-Client': 'web' }, data: { email: (await (await ctx.request.get(B + '/api/auth/session')).json()).me?.user.email ?? 'x', password: 'x' } }).catch(() => {})
// sign in again through the UI-free API, then revoke from "another tab"
const email = `ac2-${Date.now()}@example.com`
await ctx.request.post(B + '/api/auth/register', { headers: { 'X-Rover-Client': 'web' }, data: { email, password: TEST_PASSWORD, name: 'Second' } })
step = 'dashboard (2nd login)'; await page.goto(B + '/dashboard', { waitUntil: 'networkidle' }); report(step)
step = 'revoked in another tab'
await ctx.request.post(B + '/api/auth/logout', { headers: { 'X-Rover-Client': 'web' } })
await page.getByRole('link', { name: 'Projects' }).first().click()
await page.waitForTimeout(2500); report(step)
console.log(hits.length ? hits.join('\n') : 'no 401 responses')
await b.close()
