# Rover performance report (2026-12-09)

## Status: NOT TESTED (BLOCKED by missing staging)

Rover runs on one machine: a Docker Desktop and WSL2 laptop that serves the public site through a Cloudflare tunnel.
That machine is production. Load tests at 10, 50, 100, 250 or 500 concurrent users would compete with real
customer traffic, so none were run in this audit. **No numbers are claimed here.**

## What exists

- `benchmarks/autocannon/` (autocannon 8.0.0) is a reproducible runner with scenarios and levels. It saves raw
  JSON to `results/`, and nothing in it retries or hides failures.
- Earlier measurements recorded in code comments (not re-verified today):
  - nginx at 0.25 CPU reached its quota at about 1,400 requests per second on 2026-12-04, so the frontend
    container was raised to 1.0 CPU (`docker-compose.yml`)
  - each Turso round trip takes about 200–250 ms (`workers/logsink.py`)

## Known bottlenecks, from the code

| Area | Observation |
|---|---|
| Database latency | The remote Turso database adds about 200 ms per round trip. The API moves database work off the event loop (`run_in_threadpool`). Log writes are batched (200 lines or 1 s) |
| Builds | `MAX_CONCURRENT_BUILDS` slots on one BuildKit builder capped at 3 GB and 2 CPUs. Builds beyond the cap wait for a free slot |
| Worker | One worker with `max_jobs=4`. No horizontal scaling |
| Memory | All customer containers share the WSL2 VM's memory |

## How to run it safely

1. Start a separate copy of the stack (for example a `rover-e2e` compose project on another port) with its own
   throwaway Turso database.
2. Run `node benchmarks/autocannon/run.js --target http://127.0.0.1:8090 --scenario me --level d --repeat 3`.
3. Record p50, p95 and p99 latency, error rate, CPU and memory, then add them to this file with the date and the
   command used.
