# Rover known limitations (2026-12-09)

| # | Limitation | Impact | What would remove it |
|---|---|---|---|
| L1 | **Single host**: one Docker Desktop and WSL2 laptop runs the control plane, the builds and every customer app | No high availability. A laptop reboot or sleep takes everything down. No SLA can be claimed | Dedicated Linux worker hosts, separate from the control plane |
| L2 | **runc only**. gVisor (`runsc`) is supported by configuration but not installed | Containers share the host kernel. This is not VM-grade isolation for hostile code | Install gVisor or Kata on a Linux host and set `ROVER_OCI_RUNTIME=runsc` |
| L3 | **No disk quotas** on container writable layers and build workspaces | One tenant can fill the disk | XFS project quotas or `--storage-opt size=` |
| L4 | **The worker writes to the database directly** | A compromised worker has database credentials | A narrow internal API for the worker |
| L5 | **No staging environment** | Load tests and live cross-tenant penetration tests cannot run safely | A separate stack with its own throwaway database |
| L6 | **The edge network subnet is not pinned** (`rover_rover-edge`, trusted as `172.22.0.0/16` by Traefik) | If the network is recreated with another subnet, HTTPS-redirecting apps loop again | Recreate the network with a pinned subnet during a maintenance window |
| L7 | **Starting without `compose.edge.yml`** writes `localhost` routes, so every customer site answers 404 | Operator error leads to an outage | Always use `-f docker-compose.yml -f compose.edge.yml`; a guard is still to be added |
| L8 | **Connection draining is not measured** | The switch waits a grace period, then sends SIGTERM. Zero-downtime is not verified under load | Measure in-flight requests during a switch on staging |
| L9 | **A small race window between deploys of one service**: the check before promotion and the write are separate transactions | Two deploys finishing within milliseconds of each other could both switch. The newest wins in normal timing | A per-service lock |
| L10 | **Log and metric retention off by default** | Tables grow without limit | Set `LOG_RETENTION_DAYS` and `METRICS_RETENTION_DAYS` |
| L11 | **Backup restore never rehearsed** | Turso keeps point-in-time history, but restoring was never tested | Restore drill into a scratch database |
| L12 | **No key rotation tool** for `ROVER_ENCRYPTION_KEY` | Rotating the key would make stored variables unreadable | A re-encryption command |
| L13 | **Planned, not available**: managed PostgreSQL, background workers and cron jobs as service types, static/CDN hosting, paid billing | Not offered | Build and test before advertising |
| L14 | **Docker Desktop memory**: all apps share the WSL2 VM | Plan limits must stay within `.wslconfig` | A larger host |
| L15 | **Two flaky frontend tests** | Occasional red CI under load | Deterministic waits |
