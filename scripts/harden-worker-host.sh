#!/usr/bin/env bash
# Network egress restrictions for Rover worker hosts (run as root on the Docker host).
#
# Customer containers live on bridges named rover-net-<slug>. These DOCKER-USER rules stop
# them from reaching cloud metadata endpoints, private networks (including the control
# plane and the host's own services) while still allowing public internet egress.
# Re-run after Docker restarts, or install via your config management.
set -euo pipefail

CHAIN=DOCKER-USER
iptables -N ROVER-EGRESS 2>/dev/null || iptables -F ROVER-EGRESS

# Allow replies to established connections (e.g. traffic arriving through Traefik).
iptables -A ROVER-EGRESS -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
# Block metadata services and private / link-local / CGNAT ranges.
for net in 169.254.0.0/16 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 127.0.0.0/8; do
  iptables -A ROVER-EGRESS -d "$net" -j DROP
done
iptables -A ROVER-EGRESS -j RETURN

# Apply to traffic entering from any rover-net-* bridge. Docker names bridges br-<id>, so
# resolve each customer network's bridge interface.
for net in $(docker network ls --filter label=rover.managed=true --format '{{.Name}}'); do
  bridge="br-$(docker network inspect -f '{{.Id}}' "$net" | cut -c1-12)"
  iptables -C "$CHAIN" -i "$bridge" -j ROVER-EGRESS 2>/dev/null || iptables -I "$CHAIN" -i "$bridge" -j ROVER-EGRESS
done
echo "Egress rules applied to $(docker network ls --filter label=rover.managed=true -q | wc -l) Rover networks."
