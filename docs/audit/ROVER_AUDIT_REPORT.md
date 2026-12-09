# Rover audit report (2026-12-09)

**Scope.** Code review of the API, worker, engine, edge and frontend, plus probes on the live host that cannot
cause damage, plus every automated suite.

**Out of scope.** Destructive tests and load tests against production.

## Reports

| Report | Contents |
|---|---|
| [AUDIT_BASELINE.md](AUDIT_BASELINE.md) | Architecture, component inventory, problems found |
| [ROVER_REMEDIATION_REPORT.md](ROVER_REMEDIATION_REPORT.md) | Root causes, fixes, before and after evidence |
| [ROVER_SECURITY_AUDIT.md](ROVER_SECURITY_AUDIT.md) | Authentication, authorization, containers, network probes, secrets, dependencies |
| [ROVER_DEPLOYMENT_TEST_REPORT.md](ROVER_DEPLOYMENT_TEST_REPORT.md) | Lifecycle scenarios and real deployments |
| [ROVER_FRAMEWORK_COMPATIBILITY.md](ROVER_FRAMEWORK_COMPATIBILITY.md) | Framework matrix |
| [ROVER_PERFORMANCE_REPORT.md](ROVER_PERFORMANCE_REPORT.md) | Blocked: no staging; how to run safely |
| [ROVER_TEST_COVERAGE.md](ROVER_TEST_COVERAGE.md) | Suites and results |
| [ROVER_KNOWN_LIMITATIONS.md](ROVER_KNOWN_LIMITATIONS.md) | Limitations and what removes them |
| [ROVER_PRODUCTION_READINESS.md](ROVER_PRODUCTION_READINESS.md) | Acceptance criteria and verdict |
| [GRAPH_REPORT.md](../../graphify-out/GRAPH_REPORT.md) | Knowledge graph (`graphify-out/graph.json`, `graph.html`), refreshed today |

## Summary

1. **What was broken.**
   - An older deploy could replace a newer live one.
   - Apps that redirect to HTTPS looped behind the edge.
   - Expired sessions and tokens were never deleted.
   - Operator alert links pointed to `localhost`.
2. **What was fixed.** All four, each with a test or live evidence.
3. **What was tested.**
   - backend: 239 tests
   - engine: 98
   - frontend: 60, plus the production build
   - dependency audits
   - live network-isolation probes
   - read-only analysis of deployment history
4. **What passed.** Everything above; two frontend tests are flaky under load.
5. **What failed.**
   - No sandboxed runtime and no disk quotas for untrusted code.
   - Backup restore never rehearsed.
6. **What is blocked.**
   - Load tests and live cross-tenant tests (no staging).
   - Pinning the edge network subnet (needs a short outage, so owner approval).
7. **Wider beta?** No. Invite-only with trusted users: yes.
8. **Next task.** A Linux worker host with gVisor and disk quotas, then a Turso restore drill.
