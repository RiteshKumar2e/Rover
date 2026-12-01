# Website research and Rover sitemap

## Reference benchmark (render.com, structure only)
Reviewed 2026-11-30: home, pricing, docs, templates, security, about, changelog. Nothing was copied: no copy,
layouts, visuals or code. What we took is the *coverage* a mature developer-cloud site provides:

- **Navigation** groups products by job (compute, data, deploy workflow, networking/security), a
  solutions group by audience, and a resources group (templates, quickstarts, changelog, status,
  blog, company). Sign in + one primary "get started" action on the right.
- **Homepage** answers, in order: who is it for → how it works (repo → service → live) → what can
  run here → feature deep-dives → primitives list → security → closing CTA.
- **Pricing** separates *plan tiers* (features, limits) from *compute* (instance sizes), ends with a
  feature comparison matrix and a billing FAQ; every plan CTA goes to sign-up.
- **Docs** = categorized sidebar + quickstarts per framework; reference + troubleshooting.
- **Templates** carry a stack, tags, a description and a detail page with setup steps.
- **Security** covers abuse, disclosure, shared responsibility, secrets, subprocessors, compliance
  (only with evidence).
- **Changelog** = dated entries with a change type and a permalink.

## How Rover differs
- Honest availability labels on every product (Available / Partial / Planned).
- Pricing is rendered from the live plan table; no invented tiers or prices.
- No customer logos, testimonials, user counts or uptime figures until real ones exist.
- Visual language: flat, bordered, information-dense product diagrams built from Astryx
  components, not illustrations or gradients.

## Rover sitemap
```
/                              Home
/platform                      Platform overview (control / build / runtime planes)
/platform/web-services         Available
/platform/static-sites         Available
/platform/deployments          Available
/platform/observability        Available (alerts planned)
/platform/domains              Available
/platform/private-networking   Partial (tenant isolation yes; service-to-service planned)
/platform/background-workers   Planned
/platform/cron-jobs            Planned
/platform/databases            Planned
/solutions                     + /startups /developers /teams /production
/pricing
/docs, /docs/:slug             Documentation with sidebar, search, TOC, prev/next
/quickstarts
/templates, /templates/:slug   Deployment guides (no repositories are claimed)
/customers                     Illustrative scenarios only (clearly labelled)
/security
/about  /contact  /blog  /changelog  /changelog/:slug  /status
/legal/terms  /legal/privacy
```
