#!/usr/bin/env node
// Rover load-test runner (autocannon 8.0.0). See README.md.
//
//   node run.js --target https://rover.riteshkr.xyz --scenario landing --level d --label before
//   node run.js --target http://127.0.0.1:8090 --scenario me --level d --repeat 3 --docker rover-e2e
//
// Prints a summary per run and saves {summary, raw} JSON to results/. Nothing here retries, filters or
// rewrites responses: a non-2xx or a socket error is reported as a failure.
import autocannon from 'autocannon'
import { exec } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { monitorEventLoopDelay } from 'node:perf_hooks'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { LEVELS, SCENARIOS } from './scenarios.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const AUTOCANNON_VERSION = createRequire(import.meta.url)('autocannon/package.json').version

function parseArgs (argv) {
  const out = {}
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) continue
    const key = argv[i].slice(2); const next = argv[i + 1]
    if (next === undefined || next.startsWith('--')) out[key] = true
    else { out[key] = next; i++ }
  }
  return out
}

const args = parseArgs(process.argv.slice(2))
const scenarioName = args.scenario || 'landing'
const scenario = SCENARIOS[scenarioName]
const level = LEVELS[args.level || 'smoke']
if (!scenario || !level) {
  console.error(`--scenario one of: ${Object.keys(SCENARIOS).join(', ')}\n--level one of: ${Object.keys(LEVELS).join(', ')}`)
  process.exit(2)
}
const target = String(args.target || process.env.ROVER_BENCH_TARGET || 'http://127.0.0.1:8080').replace(/\/$/, '')
const connections = Number(args.connections || level.connections)
const duration = Number(args.duration || level.duration)
const workers = Number(args.workers || level.workers)
const timeout = Number(args.timeout || 10)
const warmup = Number(args.warmup ?? 5)
const repeat = Number(args.repeat || 1)
const label = String(args.label || 'run')
const dockerFilter = args.docker === true ? 'rover' : args.docker // name prefix of containers to sample

const cookie = process.env.ROVER_BENCH_COOKIE
if (scenario.auth && !cookie) {
  console.error(`"${scenarioName}" needs ROVER_BENCH_COOKIE: the rover_session cookie of a dedicated TEST account.`)
  process.exit(2)
}
const headers = { 'user-agent': 'rover-bench/1 (autocannon)', 'accept-encoding': 'gzip, br' }
if (cookie) headers.cookie = cookie.includes('=') ? cookie : `rover_session=${cookie}`
const base = {
  url: target,
  connections,
  duration,
  timeout,
  headers,
  requests: scenario.requests(process.env),
  ...(workers > 1 ? { workers } : {}) // autocannon splits `connections` evenly across worker threads
}

// Per-request error codes are only observable without worker threads (autocannon does not forward them).
const errorCodes = {}
function run (opts) {
  return new Promise((resolve, reject) => {
    const inst = autocannon(opts, (err, res) => (err ? reject(err) : resolve(res)))
    if (!opts.workers) inst.on('reqError', (e) => { const k = e.code || e.message; errorCodes[k] = (errorCodes[k] || 0) + 1 })
    process.once('SIGINT', () => inst.stop())
  })
}

function cpuTimes () {
  let idle = 0; let total = 0
  for (const c of os.cpus()) { for (const v of Object.values(c.times)) total += v; idle += c.times.idle }
  return { idle, total }
}

// Peak CPU % and memory of the target's containers, sampled every ~3 s with `docker stats`.
function dockerSampler (filter) {
  const peaks = {}; let stop = false
  const toMb = (s) => { const m = /([\d.]+)\s*([KMG]i?B)/.exec(s); if (!m) return 0; const f = { KiB: 1 / 1024, KB: 1 / 1000, MiB: 1, MB: 1, GiB: 1024, GB: 1000 }[m[2]] ?? 1; return +(m[1] * f).toFixed(1) }
  const tick = () => {
    if (stop) return
    exec('docker stats --no-stream --format "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.PIDs}}"', { timeout: 10000 }, (err, out) => {
      if (!err) {
        for (const line of out.trim().split(/\r?\n/)) {
          const [name, cpu, mem, pids] = line.split('|')
          if (!name || !name.startsWith(filter)) continue
          const p = peaks[name] ??= { cpuPctPeak: 0, memMbPeak: 0, pidsPeak: 0, samples: 0 }
          p.cpuPctPeak = Math.max(p.cpuPctPeak, parseFloat(cpu)); p.memMbPeak = Math.max(p.memMbPeak, toMb(mem))
          p.pidsPeak = Math.max(p.pidsPeak, Number(pids) || 0); p.samples++
        }
      }
      setTimeout(tick, 1000)
    })
  }
  tick()
  return () => { stop = true; return peaks }
}

async function once (rep) {
  for (const k of Object.keys(errorCodes)) delete errorCodes[k]
  const loop = monitorEventLoopDelay({ resolution: 20 }); loop.enable()
  const cpu0 = cpuTimes(); let peakRss = 0
  const rssTimer = setInterval(() => { peakRss = Math.max(peakRss, process.memoryUsage().rss) }, 500)
  const stopDocker = dockerFilter ? dockerSampler(dockerFilter) : null
  const started = new Date()
  const res = await run(base)
  clearInterval(rssTimer); loop.disable()
  const cpu1 = cpuTimes()
  const d = res.duration || duration
  const L = res.latency
  const summary = {
    label, scenario: scenarioName, target, rep, started: started.toISOString(),
    config: { connections, perWorker: workers > 1 ? Math.floor(connections / workers) : connections, workers, duration, timeout },
    requests: {
      attempted: res.requests.sent, completed: res.requests.total, ok2xx: res['2xx'], non2xx: res.non2xx,
      errors: res.errors, timeouts: res.timeouts,
      errorRatePct: res.requests.sent ? +((100 * (res.errors + res.non2xx)) / res.requests.sent).toFixed(3) : 0
    },
    throughput: { okPerSec: +(res['2xx'] / d).toFixed(1), completedPerSec: +(res.requests.total / d).toFixed(1), bytesPerSec: Math.round(res.throughput.total / d) },
    // autocannon 8 does not compute p95; p90 and p97.5 bracket it.
    latencyMs: { avg: +L.average.toFixed(1), p50: L.p50, p75: L.p75, p90: L.p90, p97_5: L.p97_5, p99: L.p99, max: L.max },
    statusCodes: res.statusCodeStats,
    errorCodes: workers > 1 ? 'n/a with workers > 1' : { ...errorCodes },
    client: {
      platform: `${os.platform()} ${os.release()}`, cpus: os.cpus().length, node: process.version, autocannon: AUTOCANNON_VERSION,
      machineCpuPct: +(100 * (1 - (cpu1.idle - cpu0.idle) / (cpu1.total - cpu0.total))).toFixed(1),
      mainLoopDelayP99Ms: +(loop.percentile(99) / 1e6).toFixed(1),
      peakRssMb: Math.round(peakRss / 1048576)
    },
    containers: stopDocker ? stopDocker() : undefined
  }
  const r = summary.requests; const l = summary.latencyMs
  console.log(`  rep ${rep}: 2xx=${r.ok2xx} non2xx=${r.non2xx} errors=${r.errors} timeouts=${r.timeouts} err%=${r.errorRatePct}  ` +
    `ok/s=${summary.throughput.okPerSec}  avg=${l.avg} p50=${l.p50} p90=${l.p90} p97.5=${l.p97_5} p99=${l.p99} max=${l.max} ms  client-cpu=${summary.client.machineCpuPct}%`)
  if (summary.containers) {
    console.log('         ' + Object.entries(summary.containers).map(([n, p]) => `${n} cpu<=${p.cpuPctPeak}% mem<=${p.memMbPeak}MB`).join('  '))
  }
  const dir = path.join(here, 'results'); mkdirSync(dir, { recursive: true })
  const file = path.join(dir, `${started.toISOString().replace(/[:.]/g, '-')}_${label}_${scenarioName}_${connections}c_r${rep}.json`)
  writeFileSync(file, JSON.stringify({ summary, raw: res }, null, 2))
  return summary
}

if (warmup > 0) {
  const w = await run({ ...base, connections: 10, duration: warmup, workers: undefined })
  console.log(`warm-up ${warmup}s @10c: ${w['2xx']} ok, ${w.non2xx} non-2xx, ${w.errors} errors (not recorded)`)
}
console.log(`${label} | ${scenarioName} @ ${target} | ${connections} connections (${workers > 1 ? `${workers} workers x ${Math.floor(connections / workers)}` : 'single thread'}) | ${duration}s | timeout ${timeout}s | autocannon ${AUTOCANNON_VERSION}`)
const runs = []
for (let i = 1; i <= repeat; i++) runs.push(await once(i))
if (repeat > 1) {
  const med = (f) => { const v = runs.map(f).sort((a, b) => a - b); return v[Math.floor(v.length / 2)] }
  console.log(`  median of ${repeat}: ok/s=${med((s) => s.throughput.okPerSec)} avg=${med((s) => s.latencyMs.avg)} ` +
    `p50=${med((s) => s.latencyMs.p50)} p90=${med((s) => s.latencyMs.p90)} p99=${med((s) => s.latencyMs.p99)} err%=${med((s) => s.requests.errorRatePct)}`)
}
