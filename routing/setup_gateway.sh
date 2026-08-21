#!/bin/bash
set -e

echo "[+] Povoluji IPv4 forwarding..."
sysctl -w net.ipv4.ip_forward=1

echo "[+] Nastavuji iptables pravidla pro 5G overlay routing..."
# Povolení průchodu paketů mezi eth0 a 5G tunelovým rozhraním
iptables -A FORWARD -i eth0 -o uesimtun0 -j ACCEPT
iptables -A FORWARD -i uesimtun0 -o eth0 -m state --state RELATED,ESTABLISHED -j ACCEPT

# NAT pro odchozí provoz přes UPF tunel (ogstun)
iptables -t nat -A POSTROUTING -s 10.45.0.0/16 -o eth0 -j MASQUERADE

echo "[+] Gateway routing je aktivní."