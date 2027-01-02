#!/bin/bash
# ==============================================================================
# DDS Isolation Guard - Host Firewall Wrapper (Proxmox VE)
# Blocks and logs any DDS/RTPS discovery, multicast, broadcast, PLEVID,
# or unauthorized unicast leaving vmbr20 toward vmbr0 / external LAN.
# Modes (/etc/dds_isolation_mode):
#   strict      - default-deny ALL NEW outbound traffic from vmbr20 (default)
#   maintenance - allows TCP 80/443 and DNS 53 for apt/git, blocks all else
# ==============================================================================
set -e

# Wait up to 30 s for /run/xtables.lock to avoid rc=4 races with Proxmox / concurrent runs
iptables() {
  command iptables -w 30 "$@"
}

# Per-bridge chain and mode file (vmbr20 keeps legacy DDS_ISOLATION_GUARD for 100% compatibility)
MODE="${1:-}"
BRIDGE_NAME="${2:-${DDS_BRIDGE:-vmbr20}}"
if [ "$BRIDGE_NAME" = "vmbr20" ]; then
  CHAIN_NAME="DDS_ISOLATION_GUARD"
  MODE_FILE="/etc/dds_isolation_mode"
else
  CHAIN_NAME="DDS_GUARD_${BRIDGE_NAME}"
  MODE_FILE="/etc/dds_isolation_mode_${BRIDGE_NAME}"
fi
MODE="${MODE:-$(cat "$MODE_FILE" 2>/dev/null || echo strict)}"
if [ "$MODE" != "strict" ] && [ "$MODE" != "maintenance" ]; then
  echo "[!] Invalid mode '$MODE' (expected: strict | maintenance)" >&2
  exit 1
fi
echo "$MODE" > "$MODE_FILE"

# 1. Kernel isolation parameters (no multicast routing, rp_filter, disable IPv6 on bridge)
cat << SYSCTL > "/etc/sysctl.d/98-dds-isolation-${BRIDGE_NAME}.conf"
net.ipv4.conf.${BRIDGE_NAME}.mc_forwarding = 0
net.ipv4.conf.vmbr0.mc_forwarding = 0
net.ipv4.conf.${BRIDGE_NAME}.rp_filter = 1
net.ipv6.conf.${BRIDGE_NAME}.disable_ipv6 = 1
SYSCTL
sysctl --system >/dev/null 2>&1 || true

# 2. Ensure ${CHAIN_NAME} chain exists and is cleanly populated
iptables -N "$CHAIN_NAME" 2>/dev/null || true
iptables -F "$CHAIN_NAME"

# Allow return traffic for explicitly DNAT-forwarded management/monitoring ports
iptables -A "$CHAIN_NAME" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN

# Silently drop local mDNS noise (avahi) without spamming leak alerts
iptables -A "$CHAIN_NAME" -d 224.0.0.251/32 -p udp --dport 5353 -m comment --comment "reason=mdns_noise" -j DROP

# Block & log RTPS / DDS discovery & data UDP/TCP ports (7400-7600)
iptables -A "$CHAIN_NAME" -p udp --dport 7400:7600 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT rtps_udp: " --log-level 4
iptables -A "$CHAIN_NAME" -p udp --dport 7400:7600 -m comment --comment "reason=rtps_udp" -j DROP
iptables -A "$CHAIN_NAME" -p tcp --dport 7400:7600 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT rtps_tcp: " --log-level 4
iptables -A "$CHAIN_NAME" -p tcp --dport 7400:7600 -m comment --comment "reason=rtps_tcp" -j DROP

# Block & log ALL IPv4 multicast (including 239.255.0.1) and broadcast
iptables -A "$CHAIN_NAME" -d 224.0.0.0/4 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT multicast: " --log-level 4
iptables -A "$CHAIN_NAME" -d 224.0.0.0/4 -m comment --comment "reason=multicast" -j DROP
iptables -A "$CHAIN_NAME" -d 255.255.255.255/32 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT broadcast: " --log-level 4
iptables -A "$CHAIN_NAME" -d 255.255.255.255/32 -m comment --comment "reason=broadcast" -j DROP

# Block & log Decosis PLEVID (UDP 5100) and 5G video stream (TCP 5000) leaving bridge
iptables -A "$CHAIN_NAME" -p udp --dport 5100 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT plevid: " --log-level 4
iptables -A "$CHAIN_NAME" -p udp --dport 5100 -m comment --comment "reason=plevid" -j DROP
iptables -A "$CHAIN_NAME" -p tcp --dport 5000 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT decosis_5g: " --log-level 4
iptables -A "$CHAIN_NAME" -p tcp --dport 5000 -m comment --comment "reason=decosis_5g" -j DROP

# Allow local Forgejo Git Mirror & PyPI registry ONLY during maintenance
FORGEJO_HOST="${DDS_FORGEJO_HOST:-192.168.0.243}"
FORGEJO_PORT="${DDS_FORGEJO_PORT:-3000}"
if [ "$MODE" = "maintenance" ] && [ -n "$FORGEJO_HOST" ]; then
  iptables -A "$CHAIN_NAME" -d "${FORGEJO_HOST}/32" -p tcp --dport "$FORGEJO_PORT" -m comment --comment "reason=maintenance_forgejo" -j RETURN
fi

# Block & log any NEW unicast from bridge toward external LAN / RFC1918 networks
for NET in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
  iptables -A "$CHAIN_NAME" -d "$NET" -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT lan_unicast: " --log-level 4
  iptables -A "$CHAIN_NAME" -d "$NET" -m comment --comment "reason=lan_unicast" -j DROP
done

if [ "$MODE" = "maintenance" ]; then
  # Allow only HTTP/HTTPS/DNS for apt-get and git during maintenance
  iptables -A "$CHAIN_NAME" -p tcp -m multiport --dports 80,443,22 -j RETURN
  iptables -A "$CHAIN_NAME" -p udp --dport 53 -j RETURN
  iptables -A "$CHAIN_NAME" -p tcp --dport 53 -j RETURN
fi

# Default-deny all remaining NEW egress from bridge (catches ephemeral DDS/UDP ports too)
iptables -A "$CHAIN_NAME" -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT other_egress: " --log-level 4
iptables -A "$CHAIN_NAME" -m comment --comment "reason=other_egress" -j DROP

# 3. Hook ${CHAIN_NAME} at position 1 of FORWARD (for traffic exiting ${BRIDGE_NAME})
while iptables -C FORWARD -i "$BRIDGE_NAME" ! -o "$BRIDGE_NAME" -j "$CHAIN_NAME" 2>/dev/null; do
  iptables -D FORWARD -i "$BRIDGE_NAME" ! -o "$BRIDGE_NAME" -j "$CHAIN_NAME"
done
iptables -I FORWARD 1 -i "$BRIDGE_NAME" ! -o "$BRIDGE_NAME" -j "$CHAIN_NAME"

# Also block multicast sent from ${BRIDGE_NAME} toward the host itself (INPUT)
while iptables -C INPUT -i "$BRIDGE_NAME" -d 224.0.0.0/4 -j "$CHAIN_NAME" 2>/dev/null; do
  iptables -D INPUT -i "$BRIDGE_NAME" -d 224.0.0.0/4 -j "$CHAIN_NAME"
done
iptables -I INPUT 1 -i "$BRIDGE_NAME" -d 224.0.0.0/4 -j "$CHAIN_NAME"

echo "[+] ${CHAIN_NAME} applied cleanly (mode=$MODE, bridge=$BRIDGE_NAME)."
