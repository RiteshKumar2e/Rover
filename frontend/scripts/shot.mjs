// Screenshot routes on a phone viewport: node scripts/shot.mjs out-dir /path ...
import { chromium, devices } from 'playwright'
// Throwaway users get a random password per run (override with ROVER_TEST_PASSWORD).
const TEST_PASSWORD = process.env.ROVER_TEST_PASSWORD || `Rv-${globalThis.crypto.randomUUID()}`
const [out, ...paths] = process.argv.slice(2)
const b = await chromium.launch()
const ctx = await b.newContext(devices['iPhone 13'])
await ctx.request.post('http://localhost:4173/api/auth/register', { headers: { 'X-Rover-Client': 'web' },
  data: { email: `shot-${Date.now()}@example.com`, password: TEST_PASSWORD, name: 'Shot' } })
for (const p of paths) {
  const page = await ctx.newPage()
  await page.goto('http://localhost:4173' + p, { waitUntil: 'networkidle' })
  await page.waitForTimeout(500)
  await page.screenshot({ path: `${out}/${p.replace(/\W+/g, '_') || 'home'}.png` })
  await page.close()
}
await b.close()
