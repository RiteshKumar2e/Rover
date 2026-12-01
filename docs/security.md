# Rover security model

Rover runs untrusted third-party code. This document lists what is implemented and what a
production deployment additionally requires.

## Implemented
| Area | Measure | Where |
|---|---|---|
| Plane separation | API has no Docker socket and never runs builds; only the worker does | `docker-compose.yml`, `app/workers/` |
| Build isolation | Customer commands run only inside BuildKit, as a non-root user, in JSON exec form (no Dockerfile injection); single-line commands enforced | `builders/dockerfile_gen.py` |
| Build secrets | Env vars passed as a BuildKit secret mount, never in image layers or history; secret values masked in logs | `dockerfile_gen.py`, `workers/logsink.py` |
| Container hardening | `--cap-drop=ALL`, `no-new-privileges`, read-only root FS + small noexec tmpfs, memory/swap, CPU and PID limits from the plan, non-root UID, ulimits, log rotation; a denylist refuses `--privileged`, `--cap-add`, host namespaces, devices and the Docker socket | `security/profile.py` |
| Tenant network isolation | One bridge network per service; control-plane network never attached | `pipeline.py`, `docker_runtime.ensure_network` |
| SSRF | Git URLs: https only, allow-listed hosts, no credentials/ports/IP literals, all resolved IPs must be public. Clones disable `file://` and hooks | `security/urls.py`, `builders/source.py` |
| Egress (host) | iptables script blocks customer networks from metadata, RFC1918, CGNAT, loopback | `scripts/harden-worker-host.sh` |
| Secrets at rest | Fernet encryption of env vars; secret values are write-only in the API | `security/crypto.py`, `routes/services.py` |
| Auth | Argon2 password hashes; opaque session tokens stored as SHA-256; HttpOnly SameSite=Lax cookie; password reset revokes all sessions; single-use hashed email tokens | `routes/auth.py`, `security/sessions.py` |
| OAuth sign-in | GitHub and Google authorization-code flow; random state in an encrypted, HttpOnly, 10-minute cookie scoped to the callback path; PKCE for Google; only provider-verified emails accepted; post-login redirect restricted to same-site paths | `routes/auth.py`, `services/oauth.py` |
| CSRF | Mutations require `X-Rover-Client` header (needs CORS preflight we don't grant); WebSocket Origin check | `main.py`, `routes/services.py` |
| HTTPS | `ENFORCE_HTTPS` redirects HTTP and sends HSTS; Traefik redirects customer apps to HTTPS when TLS is on | `main.py`, `routing/traefik.py` |
| Authorization | Every resource is resolved through org membership; other orgs' IDs return 404; role checks (owner/admin/member) | `api/deps.py` |
| Webhooks | HMAC-SHA256 signature verified in constant time | `services/github.py` |
| GitHub | App with least privilege (contents:read, metadata:read, statuses:write); installation tokens are short-lived and never stored | `services/github.py` |
| Abuse / spam | Rate limits (Redis or in-memory), honeypot field, optional Cloudflare Turnstile, verified email required to deploy, plan quotas block builds when exhausted | `security/ratelimit.py`, `security/antispam.py`, `api/deps.py` |
| Audit | `audit_logs` for sign-in, failed sign-in, deploys, env changes, domains, admin plan edits | `services/audit.py` |

## Required before hosting the public
1. **Sandboxed runtime.** Docker containers share the host kernel and are not a sufficient boundary
   for hostile code. Run customer builds and containers under gVisor (`ROVER_OCI_RUNTIME=runsc`),
   Kata Containers, or Firecracker microVMs.
2. **Dedicated worker hosts.** The worker controls a Docker daemon (root-equivalent). Put it on hosts
   that run nothing but customer workloads, separate from the control plane, with no credentials
   beyond what the worker needs. Prefer rootless Docker or a remote BuildKit with an isolated
   builder per job.
3. **Egress policy.** Apply `scripts/harden-worker-host.sh` (or equivalent cloud firewall rules)
   and add bandwidth caps.
4. **Disk quotas** for build workspaces and container writable layers (XFS project quotas /
   `--storage-opt size=`), plus build-cache eviction.
5. **Worker-to-control-plane API.** The worker currently writes to the database directly; in
   production give it a narrow internal API with its own credentials.
6. **Secrets management.** Store `ROVER_ENCRYPTION_KEY`, the GitHub App key and SMTP credentials in
   a secret manager; plan key rotation (re-encrypt env vars).
7. **GitHub installation ownership.** The setup callback links an installation to the org of the
   signed-in admin using a signed state. Add the GitHub user-to-server OAuth check
   (`GET /user/installations`) so a user can only link installations they can access.
8. Abuse monitoring (crypto-mining CPU patterns, outbound scanning) and a takedown process.
