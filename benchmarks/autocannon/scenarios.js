// Load levels and endpoint scenarios for run.js.
// Every request is a real Rover endpoint. Scenarios marked `auth` need ROVER_BENCH_COOKIE (the
// rover_session cookie of a dedicated test account, never a real user's) and most need ROVER_BENCH_ORG,
// ROVER_BENCH_PROJECT or ROVER_BENCH_SERVICE. Run them only against an isolated stack (see README.md).

export const LEVELS = {
  a: { connections: 50, duration: 60, workers: 4 },
  b: { connections: 100, duration: 60, workers: 4 },
  c: { connections: 250, duration: 60, workers: 4 },
  d: { connections: 500, duration: 60, workers: 4 }, // primary target
  e: { connections: 500, duration: 300, workers: 4 }, // stability
  smoke: { connections: 10, duration: 10, workers: 1 }
}

const get = (p) => ({ method: 'GET', path: p })
const need = (env, key) => {
  if (!env[key]) throw new Error(`set ${key} (an id owned by the benchmark test account)`)
  return env[key]
}

export const SCENARIOS = {
  // Public
  landing: { requests: () => [get('/')] }, //                     nginx: index.html (no API)
  health: { requests: () => [get('/api/health')] }, //            API: Turso + Redis checks
  status: { requests: () => [get('/api/status')] }, //            API: same checks, always 200
  config: { requests: () => [get('/api/config')] }, //            API: settings only, no database
  providers: { requests: () => [get('/api/auth/providers')] }, // API: sign-in options, no database
  // Authenticated (test account only)
  me: { auth: true, requests: () => [get('/api/auth/me')] },
  overview: { auth: true, requests: (e) => [get(`/api/orgs/${need(e, 'ROVER_BENCH_ORG')}/overview`)] },
  projects: { auth: true, requests: (e) => [get(`/api/orgs/${need(e, 'ROVER_BENCH_ORG')}/projects`)] },
  project: { auth: true, requests: (e) => [get(`/api/projects/${need(e, 'ROVER_BENCH_PROJECT')}`)] },
  services: { auth: true, requests: (e) => [get(`/api/orgs/${need(e, 'ROVER_BENCH_ORG')}/services`)] },
  service: { auth: true, requests: (e) => [get(`/api/services/${need(e, 'ROVER_BENCH_SERVICE')}`)] },
  deploys: { auth: true, requests: (e) => [get(`/api/services/${need(e, 'ROVER_BENCH_SERVICE')}/deploys`)] },
  logs: { auth: true, requests: (e) => [get(`/api/services/${need(e, 'ROVER_BENCH_SERVICE')}/logs`)] },
  events: { auth: true, requests: (e) => [get(`/api/services/${need(e, 'ROVER_BENCH_SERVICE')}/events`)] },
  metrics: { auth: true, requests: (e) => [get(`/api/services/${need(e, 'ROVER_BENCH_SERVICE')}/metrics`)] },
  envvars: { auth: true, requests: (e) => [get(`/api/services/${need(e, 'ROVER_BENCH_SERVICE')}/env`)] },
  // Mixed public page-load workload
  mixed: { requests: () => [get('/'), get('/api/config'), get('/api/auth/providers'), get('/'), get('/api/status')] }
}
// Deliberately not load-tested: write endpoints (deployment creation, env changes) and SSE log streams.
// Writes would create thousands of rows or real Docker builds; autocannon measures request/response
// cycles, not long-lived streams. See docs/PERFORMANCE_RESULTS.md for how those were checked instead.
