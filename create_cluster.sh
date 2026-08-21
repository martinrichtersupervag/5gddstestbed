#!/bin/bash
set -ex

TEMPLATE="local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst"
SSH_KEY="/root/.ssh/id_ed25519.pub"
ROOT_PASS="PavlinaRackova"
STORAGE="local-lvm"

# 1. Povoleni IPv4 smerovani v jadre
sysctl -w net.ipv4.ip_forward=1
echo "net.ipv4.ip_forward=1" > /etc/sysctl.d/99-ipforward.conf

# 2. Kontrola a vytvoreni siťoveho rozhrani vmbr20 (pokud neexistuje)
if ! ip link show vmbr20 >/dev/null 2>&1; then
  echo "[+] Konfiguruji a zapinam rozhrani vmbr20..."
  ip link add name vmbr20 type bridge || true
  ip addr add 192.168.20.1/24 dev vmbr20 || true
  ip link set dev vmbr20 up
fi

# 3. Nastaveni NAT (maskarady) a firewallových pravidel pro pristup k internetu
iptables -t nat -C POSTROUTING -s 192.168.20.0/24 -o vmbr0 -j MASQUERADE 2>/dev/null || \
  iptables -t nat -A POSTROUTING -s 192.168.20.0/24 -o vmbr0 -j MASQUERADE

iptables -C FORWARD -i vmbr20 -j ACCEPT 2>/dev/null || \
  iptables -A FORWARD -i vmbr20 -j ACCEPT

iptables -C FORWARD -o vmbr20 -m state --state RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || \
  iptables -A FORWARD -o vmbr20 -m state --state RELATED,ESTABLISHED -j ACCEPT

# 4. Vygenerovani SSH klice, pokud jeste neexistuje
if [ ! -f "$SSH_KEY" ]; then
  ssh-keygen -t ed25519 -N "" -f /root/.ssh/id_ed25519
fi

# 5. Vytvoreni kontejneru
echo "[+] Vytvarim CT 201 (DDS Node)..."
pct create 201 $TEMPLATE \
  --hostname dds-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.11/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY \
  --rootfs ${STORAGE}:20 \
  --memory 1024 --swap 1024 --cores 2 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT 202 (ROS2 / Gazebo Node)..."
pct create 202 $TEMPLATE \
  --hostname ros2-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.12/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY \
  --rootfs ${STORAGE}:50 \
  --memory 3072 --swap 2048 --cores 4 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT 203 (5G Gateway Node)..."
pct create 203 $TEMPLATE \
  --hostname gateway-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.13/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY \
  --rootfs ${STORAGE}:30 \
  --memory 1536 --swap 1024 --cores 2 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT 204 (Monitoring Node)..."
pct create 204 $TEMPLATE \
  --hostname monitor-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.14/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY \
  --rootfs ${STORAGE}:20 \
  --memory 1024 --swap 1024 --cores 1 --features nesting=1 --unprivileged 0

# 6. Spusteni kontejneru
echo "[+] Spoustim vsechny kontejnery..."
for ID in 201 202 203 204; do
  pct start $ID
done

echo "[+] Hotovo! Vsechny kontejnery 201–204 jsou vytvoreny, propojeny a maji pristup k internetu."
EOF

chmod +x /root/create_cluster.sh