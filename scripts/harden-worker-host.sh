#!/usr/bin/env sh
# Network egress restrictions for Rover worker hosts (run as root on the Docker host, or inside the
# Docker Desktop VM; see "Docker Desktop" below). Idempotent: safe to re-run.
#
# Customer containers live on bridges Rover names rvr<hash> (rover_engine/orchestration/docker_runtime.py,
# bridge_name). ONE wildcard rule (-i rvr+) therefore covers every customer network, including networks
# created after this script ran. Networks created by older Rover versions (bridge br-<id>) are added
# individually when the docker CLI is available; redeploying those services does not rename them, so
# re-run this script after upgrading, or recreate their networks.
#
# Blocks customer containers from: cloud metadata (169.254/16), private networks (RFC1918), CGNAT,
# loopback, and on Docker Desktop host.docker.internal (192.168.65.254), which forwards to every service
# bound to the host's 127.0.0.1. Public internet egress stays allowed.
#
# Docker sets bridge-nf-call-iptables=1, so traffic *inside* a bridge (Traefik or the worker's health
# check -> app) also passes DOCKER-USER. Traffic towards a customer bridge (-o rvr+) is handed back to
# Docker's own rules, which already isolate customer networks from each other; without that exemption
# the private-range DROP would cut Traefik and health checks off from the apps.
#
# The egress-guard service in docker-compose.yml runs this script on start and re-runs it whenever the rules
# disappear (Docker or its VM restarted), so with the compose stack nothing has to be done by hand.
#
# Docker Desktop (Windows/macOS) by hand: rules live in its VM and are lost when Docker Desktop restarts:
#   docker run --rm --privileged --net=host -v "$PWD/scripts:/s:ro" alpine:3 \
#     sh -c "apk add -q iptables && IPTABLES=iptables-nft sh /s/harden-worker-host.sh"
# Remove:  ... sh -c "apk add -q iptables && IPTABLES=iptables-nft sh /s/harden-worker-host.sh --remove"
set -eu

IPT="${IPTABLES:-iptables}"
CHAIN=DOCKER-USER
PREFIX=rvr+

if [ "${1:-}" = "--remove" ]; then
  while $IPT -D "$CHAIN" -i "$PREFIX" -j ROVER-EGRESS 2>/dev/null; do :; done
  for rule in $($IPT -S "$CHAIN" | grep -- '-j ROVER-EGRESS' | sed 's/^-A //' | tr ' ' '|'); do
    $IPT -D $(echo "$rule" | tr '|' ' ') || true
  done
  $IPT -F ROVER-EGRESS 2>/dev/null || true
  $IPT -X ROVER-EGRESS 2>/dev/null || true
  echo "Rover egress rules removed."
  exit 0
fi

$IPT -N ROVER-EGRESS 2>/dev/null || $IPT -F ROVER-EGRESS

# Traefik joins every customer network; its Prometheus entrypoint (per-route traffic of all tenants)
# must not be reachable from there. Prometheus scrapes it over the monitoring network, not an rvr bridge.
$IPT -A ROVER-EGRESS -p tcp --dport "${TRAEFIK_METRICS_PORT:-8082}" -j REJECT --reject-with tcp-reset
# Towards a customer bridge (same-network traffic, Traefik/worker -> app): Docker's rules decide.
$IPT -A ROVER-EGRESS -o "$PREFIX" -j RETURN
# Replies to connections that arrived through Traefik or the worker.
$IPT -A ROVER-EGRESS -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
for net in 169.254.0.0/16 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 127.0.0.0/8; do
  $IPT -A ROVER-EGRESS -d "$net" -j REJECT --reject-with icmp-net-prohibited
done
$IPT -A ROVER-EGRESS -j RETURN

$IPT -C "$CHAIN" -i "$PREFIX" -j ROVER-EGRESS 2>/dev/null || $IPT -I "$CHAIN" 1 -i "$PREFIX" -j ROVER-EGRESS

# Networks from older Rover versions still use Docker's default br-<id> bridge names.
legacy=0
if command -v docker >/dev/null 2>&1; then
  for net in $(docker network ls --filter label=rover.managed=true --format '{{.Name}}'); do
    bridge="$(docker network inspect -f '{{index .Options "com.docker.network.bridge.name"}}' "$net")"
    case "$bridge" in rvr*) continue ;; esac
    bridge="br-$(docker network inspect -f '{{.Id}}' "$net" | cut -c1-12)"
    $IPT -I ROVER-EGRESS 2 -o "$bridge" -j RETURN  # after the metrics REJECT (rule 1)
    $IPT -C "$CHAIN" -i "$bridge" -j ROVER-EGRESS 2>/dev/null || $IPT -I "$CHAIN" 1 -i "$bridge" -j ROVER-EGRESS
    legacy=$((legacy + 1))
  done
fi
echo "Rover egress rules applied: all rvr* bridges (current and future) + $legacy legacy network(s)."
