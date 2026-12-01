# Launch checklist status

Verified with `frontend/scripts/audit.mjs` (headless Chromium, iPhone 13 emulation and 1280px
desktop, axe-core WCAG 2 A/AA) against a production build and a running API.

| Item | Status | Notes |
|---|---|---|
| No horizontal scroll / mobile overflow | Done | Audit: 0 px overflow and no clipped elements on 19 routes × 2 viewports |
| Meta titles & descriptions | Done | Per-route `<title>`, description, Open Graph and Twitter tags (`hooks/usePageMeta.ts`) |
| Favicon | Done | `favicon.svg` + `apple-touch-icon.png` |
| Social preview image | Done | `public/og-image.jpg` 1200×630, 33 KB |
| Image compression / alt text | Done | Only two raster images, both generated small; no `<img>` without alt; icons carry labels |
| Sitemap & robots.txt | Done | Generated at build; sitemap needs `VITE_SITE_URL` |
| Mobile menu | Done | Public nav collapses to a menu; dashboard top bar adapts (search in content, icon account menu) |
| Custom 404 page | Done | Inside the site layout, with links home and to docs |
| Empty states | Done | Projects, services, deployments, domains, logs, metrics, notifications |
| Error & success messages | Done | Form errors, API errors, toasts for actions, success banners |
| Form validation | Done | Zod on the client, Pydantic on the server |
| Broken links | Done | Audit: 20 internal links, none broken; footer hides GitHub/Contact when unset |
| Clickable email | Done | `mailto:` links for the contact address (footer, legal pages) |
| Color contrast | Done | axe reported no violations on any audited page |
| Page load speed | Checked | ~1.2–1.5 s to network idle on a local preview; main JS chunk ~1 MB raw (React + Astryx); routes are lazy-loaded |
| Terms & Privacy | Done, needs review | Real text describing actual data handling; set `VITE_LEGAL_ENTITY` and `VITE_CONTACT_EMAIL`; have counsel review |
| Cookie consent | Done | One essential cookie; analytics only after opt-in |
| Analytics | Ready, off by default | Plausible-compatible; set `VITE_ANALYTICS_SCRIPT_URL` + `VITE_ANALYTICS_DOMAIN` |
| Spam protection | Done | Honeypot + rate limits always; Turnstile when keys are set |
| Remove frontend secrets | Done | Bundle scanned; only public `VITE_*` values are referenced |
| Enforce HTTPS | Done | `ENFORCE_HTTPS=true` (redirect + HSTS), `COOKIE_SECURE=true`, Traefik HTTPS redirect |
| Single clear CTA | Done | Hero has one primary CTA; secondary is low-emphasis |
| Test on a real mobile device | Not done | Only emulated in Chromium; test on physical iOS/Android before launch |
| Placeholder text | Done | Remaining "example" values are labelled previews or input hints |
