// Renders public/og-image.jpg (1200x630) and public/apple-touch-icon.png (180x180) from the brand mark
// in public/favicon.svg. Run: node scripts/make-images.mjs  (PW_CHANNEL=msedge to use the system browser)
import { readFileSync } from 'node:fs'
import { chromium } from 'playwright'

const mark = readFileSync(new URL('../public/favicon.svg', import.meta.url), 'utf8')
const sized = (px) => mark.replace('<svg ', `<svg width="${px}" height="${px}" `)
const fonts = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@125,700&family=IBM+Plex+Sans:wght@400;500&family=IBM+Plex+Mono:wght@500&display=block">'
const og = `<html><head>${fonts}</head><body style="margin:0;width:1200px;height:630px;box-sizing:border-box;padding:84px 96px;background:#0D0F14;color:#ECEDF0;font-family:'IBM Plex Sans',sans-serif;
background-image:linear-gradient(rgba(255,255,255,.045) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.045) 1px,transparent 1px);background-size:24px 24px;display:flex;flex-direction:column;justify-content:space-between">
<div style="display:flex;align-items:center;gap:22px">${sized(76)}<span style="font:700 60px/1 Archivo,sans-serif;font-stretch:125%;letter-spacing:-.01em">Rover</span></div>
<div><div style="font-size:68px;font-weight:500;letter-spacing:-.035em;line-height:1.04">Ship from Git.<br><span style="color:#9CA1AD">See exactly what runs.</span></div>
<div style="margin-top:28px;font:500 22px 'IBM Plex Mono',monospace;color:#9CA1AD;letter-spacing:.02em">BUILD · HEALTH-CHECK · RUN</div></div></body></html>`

const b = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {})
const p = await b.newPage({ viewport: { width: 1200, height: 630 } })
await p.setContent(og, { waitUntil: 'networkidle' })
await p.screenshot({ path: 'public/og-image.jpg', type: 'jpeg', quality: 86 })
await p.setViewportSize({ width: 180, height: 180 })
await p.setContent(`<html><body style="margin:0;width:180px;height:180px;display:grid;place-items:center;background:#0D0F14">${sized(128)}</body></html>`)
await p.screenshot({ path: 'public/apple-touch-icon.png' })
await b.close()
