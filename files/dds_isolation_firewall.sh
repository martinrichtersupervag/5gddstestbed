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

MODE_FILE="/etc/dds_isolation_mode"
MODE="${1:-$(cat "$MODE_FILE" 2>/dev/null || echo strict)}"
BRIDGE_NAME="${2:-${DDS_BRIDGE:-vmbr20}}"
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

# 2. Ensure DDS_ISOLATION_GUARD chain exists and is cleanly populated
iptables -N DDS_ISOLATION_GUARD 2>/dev/null || true
iptables -F DDS_ISOLATION_GUARD

# Allow return traffic for explicitly DNAT-forwarded management/monitoring ports
iptables -A DDS_ISOLATION_GUARD -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN

# Silently drop local mDNS noise (avahi) without spamming leak alerts
iptables -A DDS_ISOLATION_GUARD -d 224.0.0.251/32 -p udp --dport 5353 -m comment --comment "reason=mdns_noise" -j DROP

# Block & log RTPS / DDS discovery & data UDP/TCP ports (7400-7600)
iptables -A DDS_ISOLATION_GUARD -p udp --dport 7400:7600 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT rtps_udp: " --log-level 4
iptables -A DDS_ISOLATION_GUARD -p udp --dport 7400:7600 -m comment --comment "reason=rtps_udp" -j DROP
iptables -A DDS_ISOLATION_GUARD -p tcp --dport 7400:7600 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT rtps_tcp: " --log-level 4
iptables -A DDS_ISOLATION_GUARD -p tcp --dport 7400:7600 -m comment --comment "reason=rtps_tcp" -j DROP

# Block & log ALL IPv4 multicast (including 239.255.0.1) and broadcast
iptables -A DDS_ISOLATION_GUARD -d 224.0.0.0/4 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT multicast: " --log-level 4
iptables -A DDS_ISOLATION_GUARD -d 224.0.0.0/4 -m comment --comment "reason=multicast" -j DROP
iptables -A DDS_ISOLATION_GUARD -d 255.255.255.255/32 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT broadcast: " --log-level 4
iptables -A DDS_ISOLATION_GUARD -d 255.255.255.255/32 -m comment --comment "reason=broadcast" -j DROP

# Block & log Decosis PLEVID (UDP 5100) and 5G video stream (TCP 5000) leaving vmbr20
iptables -A DDS_ISOLATION_GUARD -p udp --dport 5100 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT plevid: " --log-level 4
iptables -A DDS_ISOLATION_GUARD -p udp --dport 5100 -m comment --comment "reason=plevid" -j DROP
iptables -A DDS_ISOLATION_GUARD -p tcp --dport 5000 -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT decosis_5g: " --log-level 4
iptables -A DDS_ISOLATION_GUARD -p tcp --dport 5000 -m comment --comment "reason=decosis_5g" -j DROP

# Block & log any NEW unicast from vmbr20 toward external LAN / RFC1918 networks
for NET in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
  iptables -A DDS_ISOLATION_GUARD -d "$NET" -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT lan_unicast: " --log-level 4
  iptables -A DDS_ISOLATION_GUARD -d "$NET" -m comment --comment "reason=lan_unicast" -j DROP
done

if [ "$MODE" = "maintenance" ]; then
  # Allow only HTTP/HTTPS/DNS for apt-get and git during maintenance
  iptables -A DDS_ISOLATION_GUARD -p tcp -m multiport --dports 80,443,22 -j RETURN
  iptables -A DDS_ISOLATION_GUARD -p udp --dport 53 -j RETURN
  iptables -A DDS_ISOLATION_GUARD -p tcp --dport 53 -j RETURN
fi

# Default-deny all remaining NEW egress from vmbr20 (catches ephemeral DDS/UDP ports too)
iptables -A DDS_ISOLATION_GUARD -m limit --limit 10/sec --limit-burst 20 -j LOG --log-prefix "DDS_LEAK_ATTEMPT other_egress: " --log-level 4
iptables -A DDS_ISOLATION_GUARD -m comment --comment "reason=other_egress" -j DROP

# 3. Hook DDS_ISOLATION_GUARD at position 1 of FORWARD (for traffic exiting ${BRIDGE_NAME})
while iptables -C FORWARD -i "$BRIDGE_NAME" ! -o "$BRIDGE_NAME" -j DDS_ISOLATION_GUARD 2>/dev/null; do
  iptables -D FORWARD -i "$BRIDGE_NAME" ! -o "$BRIDGE_NAME" -j DDS_ISOLATION_GUARD
done
iptables -I FORWARD 1 -i "$BRIDGE_NAME" ! -o "$BRIDGE_NAME" -j DDS_ISOLATION_GUARD

# Also block multicast sent from ${BRIDGE_NAME} toward the host itself (INPUT)
while iptables -C INPUT -i "$BRIDGE_NAME" -d 224.0.0.0/4 -j DDS_ISOLATION_GUARD 2>/dev/null; do
  iptables -D INPUT -i "$BRIDGE_NAME" -d 224.0.0.0/4 -j DDS_ISOLATION_GUARD
done
iptables -I INPUT 1 -i "$BRIDGE_NAME" -d 224.0.0.0/4 -j DDS_ISOLATION_GUARD

echo "[+] DDS_ISOLATION_GUARD applied cleanly (mode=$MODE, bridge=$BRIDGE_NAME)."
