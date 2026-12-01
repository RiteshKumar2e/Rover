// node scripts/shots.mjs <outDir>  — key pages at desktop and phone sizes, plus open menus.
import { chromium } from 'playwright'
const out = process.argv[2]
const B = 'http://localhost:4173'
const b = await chromium.launch()
for (const [name, vp] of [['desktop', { width: 1440, height: 900 }], ['mobile', { width: 390, height: 844 }]]) {
  const ctx = await b.newContext({ viewport: vp, isMobile: name === 'mobile', hasTouch: name === 'mobile' })
  for (const p of ['/', '/platform/web-services', '/docs/getting-started', '/pricing', '/templates', '/login']) {
    const page = await ctx.newPage()
    await page.goto(B + p, { waitUntil: 'networkidle' })
    const consent = page.getByRole('button', { name: 'Got it' })
    if (await consent.count()) await consent.click()
    await page.screenshot({ path: `${out}/${name}_${p.replace(/\W+/g, '_') || 'home'}.png` })
    await page.close()
  }
  const page = await ctx.newPage()
  await page.goto(B + '/', { waitUntil: 'networkidle' })
  if (name === 'desktop') await page.getByRole('button', { name: 'Platform' }).first().click()
  else await page.getByRole('button', { name: /navigation/i }).first().click()
  await page.waitForTimeout(500)
  await page.screenshot({ path: `${out}/${name}_menu.png` })
  await ctx.close()
}
await b.close()
