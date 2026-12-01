// Renders public/og-image.jpg (1200x630) and public/apple-touch-icon.png (180x180).
import { chromium } from 'playwright'
const mark = `<svg viewBox="0 0 32 32" width="WIDTH" height="WIDTH"><rect width="32" height="32" rx="7" fill="#111827"/><path d="M9 22V10h7.2a4.3 4.3 0 0 1 1.3 8.4L22 22h-3.6l-4-3.4H12.4V22zm3.4-6.3h3.6a1.6 1.6 0 0 0 0-3.2h-3.6z" fill="#fff"/></svg>`
const og = `<html><body style="margin:0;width:1200px;height:630px;background:#fafafa;font-family:system-ui,Segoe UI,sans-serif;display:flex;flex-direction:column;justify-content:center;padding:0 96px;box-sizing:border-box;border-bottom:12px solid #111827">
<div style="display:flex;align-items:center;gap:20px">${mark.replaceAll('WIDTH', '72')}<span style="font-size:56px;font-weight:600;color:#111827">Rover</span></div>
<div style="font-size:64px;font-weight:600;color:#111827;margin-top:48px;line-height:1.1">Your code deserves<br>a better place to run.</div>
<div style="font-size:30px;color:#4b5563;margin-top:28px">Build. Deploy. Run.</div></body></html>`
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1200, height: 630 } })
await p.setContent(og)
await p.screenshot({ path: 'public/og-image.jpg', type: 'jpeg', quality: 82 })
await p.setViewportSize({ width: 180, height: 180 })
await p.setContent(`<html><body style="margin:0;background:#111827">${mark.replaceAll('WIDTH', '180').replace('rx="7"', 'rx="0"')}</body></html>`)
await p.screenshot({ path: 'public/apple-touch-icon.png', omitBackground: false })
await b.close()
