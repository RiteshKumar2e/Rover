import { chromium } from 'playwright'
// Throwaway users get a random password per run (override with ROVER_TEST_PASSWORD).
const TEST_PASSWORD = process.env.ROVER_TEST_PASSWORD || `Rv-${globalThis.crypto.randomUUID()}`
const out = process.argv[2]
const B = 'http://localhost:4173'
const b = await chromium.launch()
const ctx = await b.newContext({ viewport: { width: 1280, height: 800 } })
const page = await ctx.newPage()
await page.goto(B + '/login', { waitUntil: 'networkidle' })
if (await page.getByRole('button', { name: 'Got it' }).count()) await page.getByRole('button', { name: 'Got it' }).click()
await page.screenshot({ path: `${out}/login.png` })
await ctx.request.post(B + '/api/auth/register', { headers: { 'X-Rover-Client': 'web' }, data: { email: `t-${Date.now()}@example.com`, password: TEST_PASSWORD, name: 'Theme Test' } })
await page.goto(B + '/dashboard', { waitUntil: 'networkidle' })
await page.getByRole('button', { name: 'Theme Test' }).click()
await page.waitForTimeout(400)
await page.screenshot({ path: `${out}/theme-menu.png` })
await page.getByRole('menuitemradio', { name: /Dark/ }).click()
await page.waitForTimeout(400)
await page.screenshot({ path: `${out}/theme-dark.png` })
await b.close()
