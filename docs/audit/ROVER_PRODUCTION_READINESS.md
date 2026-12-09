# Rover production readiness (2026-12-09)

## Verdict

Rover is suitable for a **small, invite-only beta with trusted users**. It is **not ready for a wider public
beta**. Two acceptance criteria fail:
- hostile-code isolation (no sandboxed runtime, no disk quotas)
- verified backup and recovery

Three more are not yet proven: load behaviour, zero-downtime under load, and live cross-tenant testing on staging.

## Acceptance criteria

| Criterion | Result | Evidence or blocker |
|---|---|---|
| Authentication works reliably | PASS | Auth suites; live sign-in in use |
| Workspace isolation verified | PARTIAL | PASS in tests (`test_outsider_cannot_read_or_change_any_resource_of_another_org`); live cross-tenant test BLOCKED (no staging) |
| GitHub integration works | PASS | Tests; live auto-deploys |
| Supported frameworks deploy | PARTIAL | Live: Django, Next.js, Node, SPA. Go, Rust and Java smoke builds not re-run today |
| Failed deploys preserve the previous release | PASS | `test_build_failure_keeps_previous_version_live` |
| Health checks control activation | PASS | Health-check tests |
| Rollback works | PASS | `test_rollback_skips_build` |
| Runtime crashes handled | PASS | Crash tests; crash reason extracted |
| Logs are real application output | PASS | Logs come from `docker logs` and BuildKit output; masked |
| Metrics are real | PASS | `docker stats` sampled by `runtime_sweep`; bandwidth from Traefik counters |
| Secrets protected | PASS | Encrypted at rest, write-only, BuildKit secret mounts, masked logs |
| Domain routing and HTTPS | PASS | Live: services on `*.riteshkr.xyz` answer 200 over HTTPS; redirect loop fixed |
| Quotas enforced | PASS | `test_quotas.py`, bandwidth block test |
| No critical vulnerability unresolved | FAIL | L2 and L3 in [ROVER_KNOWN_LIMITATIONS.md](ROVER_KNOWN_LIMITATIONS.md): no sandboxed runtime and no disk quotas while running untrusted code |
| No major frontend action broken | PARTIAL | Unit and route tests pass; browser audit not re-run today |
| Backup and recovery verified | FAIL | A restore has never been rehearsed (L11) |
| Every AVAILABLE feature passes its tests | PASS | See [ROVER_FRAMEWORK_COMPATIBILITY.md](ROVER_FRAMEWORK_COMPATIBILITY.md); unverified items are labelled |

## Operations

| Item | Status |
|---|---|
| Operator alerts by email | AVAILABLE (`ALERT_INBOX`) |
| Worker crash recovery | AVAILABLE (stale deployment and orphaned job sweeps) |
| Egress firewall reapplied after a Docker restart | AVAILABLE (`egress-guard`) |
| Grafana, Prometheus, Loki | Present in compose; dashboard accuracy not re-verified today |
| Host and disk monitoring | Not automated |
| Incident runbook | See the README (Troubleshooting, Backup and recovery). Missing: a formal on-call or incident procedure |

## Next highest-priority engineering task

Move customer workloads to a **Linux worker host running gVisor (`runsc`) with disk quotas**. Then rehearse a
**Turso restore**. These two items block a wider beta.
