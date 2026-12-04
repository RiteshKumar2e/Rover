import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type Plugin } from 'vite'

// The API is proxied in development so session cookies stay same-origin.
const api = process.env.ROVER_API_PROXY ?? 'http://127.0.0.1:8000'

const PUBLIC_ROUTES = ['/', '/pricing', '/platform', '/platform/web-services', '/platform/frontend-apps',
  '/platform/deployments', '/platform/observability', '/platform/domains', '/platform/private-networking',
  '/platform/background-workers', '/platform/cron-jobs', '/platform/databases', '/solutions', '/solutions/startups',
  '/solutions/developers', '/solutions/teams', '/solutions/production', '/docs', '/quickstarts', '/templates',
  '/customers', '/security', '/about', '/contact', '/blog', '/changelog', '/status', '/legal/terms', '/legal/privacy',
  '/register', '/login']

/** SEO files: robots.txt always; sitemap.xml and absolute social-image URLs when VITE_SITE_URL is set. */
function seo(siteUrl: string | undefined): Plugin {
  const site = siteUrl?.replace(/\/$/, '')
  return {
    name: 'rover-seo',
    transformIndexHtml: (html) => html.replaceAll('%ROVER_OG_IMAGE%', `${site ?? ''}/og-image.jpg`),
    generateBundle() {
      const robots = ['User-agent: *', 'Allow: /', 'Disallow: /dashboard', 'Disallow: /api/',
        'Disallow: /verify-email', 'Disallow: /reset-password', ...(site ? [`Sitemap: ${site}/sitemap.xml`] : [])]
      this.emitFile({ type: 'asset', fileName: 'robots.txt', source: robots.join('\n') + '\n' })
      if (site) {
        const urls = PUBLIC_ROUTES.map((p) => `  <url><loc>${site}${p}</loc></url>`).join('\n')
        this.emitFile({ type: 'asset', fileName: 'sitemap.xml',
          source: `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n` })
      }
    },
  }
}

export default defineConfig(({ mode }) => {
  // Frontend settings live in frontend/.env (public VITE_* values only).
  const env = loadEnv(mode, fileURLToPath(new URL('.', import.meta.url)), 'VITE_')
  return {
    plugins: [react(), seo(env.VITE_SITE_URL)],
    // A second dev server (e.g. a throwaway audit instance) must not share the dependency cache with
    // `npm run dev`, or each re-optimisation breaks the other's open tabs ("Outdated Optimize Dep").
    cacheDir: process.env.ROVER_VITE_CACHE_DIR || 'node_modules/.vite',
    server: {
      port: 5173,
      // Allow tunnels (e.g. `ngrok http 5173`) so GitHub webhooks can reach the dev server.
      allowedHosts: ['.ngrok-free.app', '.ngrok.app', '.ngrok.io'],
      proxy: {
        '/api': { target: api, changeOrigin: true, ws: true },
      },
    },
  }
})
