// Rover's production server for front-end builds (React/Vite, Vue, Angular, Astro, plain HTML, ...).
// Rover copies this file into the build as .rover/spa-server.mjs; the app runs as a managed Node.js
// web service:   node .rover/spa-server.mjs <build-output-dir>
// Node built-ins only: the customer's project gains no dependency and its files are never modified.
//
//  * listens on $PORT (Rover assigns it), all interfaces
//  * real files first; any other GET for a page falls back to index.html (client-side routing)
//  * hashed assets (/assets/*, name.<hash>.js) cached for a year as immutable; HTML always revalidated
//  * gzip for text types when the client accepts it; ETag / Last-Modified with 304 responses
//  * never serves dotfiles or anything outside the build directory; no directory listings
//  * stops accepting connections on SIGTERM and exits once in-flight responses finish
import { createServer } from 'node:http'
import { createReadStream, promises as fs } from 'node:fs'
import { extname, join, normalize, resolve, sep } from 'node:path'
import { createGzip } from 'node:zlib'

const ROOT = resolve(process.argv[2] || 'dist')
const PORT = Number(process.env.PORT || 10000)
const INDEX = join(ROOT, 'index.html')

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.htm': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8', '.webmanifest': 'application/manifest+json; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8', '.xml': 'application/xml; charset=utf-8', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp',
  '.avif': 'image/avif', '.ico': 'image/x-icon', '.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf',
  '.otf': 'font/otf', '.wasm': 'application/wasm', '.mp4': 'video/mp4', '.webm': 'video/webm', '.mp3': 'audio/mpeg',
  '.pdf': 'application/pdf'
}
const COMPRESSIBLE = /^(text\/|application\/(json|javascript|xml|manifest\+json|wasm)|image\/svg)/
const HASHED = /(^|\/)assets\/|[.-][A-Za-z0-9_-]{8,}\.(js|mjs|css|woff2?|png|jpe?g|svg|webp|avif)$/

async function fileAt (urlPath) {
  let p
  try { p = decodeURIComponent(urlPath.split('?')[0]) } catch { return null }
  // No dotfiles or ".." segments (.env, .git), except the public .well-known/ directory.
  if (p.includes('\0') || p.split('/').some((s) => s.startsWith('.') && s !== '.well-known')) return null
  const full = normalize(join(ROOT, p))
  if (full !== ROOT && !full.startsWith(ROOT + sep)) return null
  for (const candidate of [full, join(full, 'index.html')]) {
    try {
      const st = await fs.stat(candidate)
      if (st.isFile()) return { path: candidate, st }
    } catch { /* not found */ }
  }
  return null
}

function send (req, res, file, status = 200) {
  const type = TYPES[extname(file.path).toLowerCase()] || 'application/octet-stream'
  const etag = `W/"${file.st.size.toString(16)}-${Math.floor(file.st.mtimeMs).toString(16)}"`
  const rel = file.path.slice(ROOT.length).replaceAll(sep, '/')
  res.setHeader('Content-Type', type)
  res.setHeader('X-Content-Type-Options', 'nosniff')
  res.setHeader('ETag', etag)
  res.setHeader('Last-Modified', file.st.mtime.toUTCString())
  res.setHeader('Cache-Control', type.startsWith('text/html') ? 'no-cache'
    : HASHED.test(rel) ? 'public, max-age=31536000, immutable' : 'public, max-age=3600')
  res.setHeader('Vary', 'Accept-Encoding')
  if (status === 200 && req.headers['if-none-match'] === etag) { res.writeHead(304); return res.end() }
  const gzip = COMPRESSIBLE.test(type) && file.st.size > 1024 && /\bgzip\b/.test(req.headers['accept-encoding'] || '')
  if (gzip) res.setHeader('Content-Encoding', 'gzip')
  else res.setHeader('Content-Length', file.st.size)
  res.writeHead(status)
  if (req.method === 'HEAD') return res.end()
  const stream = createReadStream(file.path)
  stream.on('error', () => res.destroy())
  ;(gzip ? stream.pipe(createGzip({ level: 6 })) : stream).pipe(res)
}

const server = createServer(async (req, res) => {
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { Allow: 'GET, HEAD', 'Content-Type': 'text/plain' })
    return res.end('Method Not Allowed')
  }
  const file = await fileAt(req.url || '/')
  if (file) return send(req, res, file)
  // Unknown path: a page route of the single-page app gets index.html; a missing asset gets a 404.
  const wantsPage = !extname((req.url || '/').split('?')[0]) || (req.headers.accept || '').includes('text/html')
  if (wantsPage) {
    try { return send(req, res, { path: INDEX, st: await fs.stat(INDEX) }) } catch { /* no index.html */ }
  }
  res.writeHead(404, { 'Content-Type': 'text/plain', 'Cache-Control': 'no-cache' })
  res.end('Not Found')
})
server.keepAliveTimeout = 65_000 // longer than common proxy idle timeouts

fs.stat(INDEX).catch(() => console.warn(`warning: ${INDEX} not found; check the build output directory`))
server.listen(PORT, '0.0.0.0', () => console.log(`Serving ${ROOT} on port ${PORT}`))
for (const sig of ['SIGTERM', 'SIGINT']) {
  process.on(sig, () => {
    console.log(`${sig} received, finishing in-flight requests`)
    server.close(() => process.exit(0))
    setTimeout(() => process.exit(0), 10_000).unref()
  })
}
