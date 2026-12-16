#!/bin/bash
set -ex

TEMPLATE_UBUNTU="local:vztmpl/ubuntu-22.04-standard_22.04-1_amd64.tar.zst"
TEMPLATE_DEBIAN="local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst"
SSH_KEY_PUB="/root/.ssh/id_ed25519.pub"
SSH_KEY_PRIV="/root/.ssh/id_ed25519"
ROOT_PASS="PavlinaRackova"
STORAGE="local-lvm"

# 1. Povoleni IPv4 smerovani v jadre
sysctl -w net.ipv4.ip_forward=1
echo "net.ipv4.ip_forward=1" > /etc/sysctl.d/99-ipforward.conf

# 2. Kontrola a vytvoreni sitoveho rozhrani vmbr20 (pokud neexistuje)
if ! ip link show vmbr20 >/dev/null 2>&1; then
  echo "[+] Konfiguruji a zapinam rozhrani vmbr20..."
  ip link add name vmbr20 type bridge || true
  ip addr add 192.168.20.1/24 dev vmbr20 || true
  ip link set dev vmbr20 up
fi

# 3. Nastaveni NAT (maskarady) a firewallovych pravidel pro pristup k internetu
iptables -t nat -C POSTROUTING -s 192.168.20.0/24 -o vmbr0 -j MASQUERADE 2>/dev/null || \
  iptables -t nat -A POSTROUTING -s 192.168.20.0/24 -o vmbr0 -j MASQUERADE

iptables -C FORWARD -i vmbr20 -j ACCEPT 2>/dev/null || \
  iptables -A FORWARD -i vmbr20 -j ACCEPT

iptables -C FORWARD -o vmbr20 -m state --state RELATED,ESTABLISHED 2>/dev/null || \
  iptables -A FORWARD -o vmbr20 -m state --state RELATED,ESTABLISHED -j ACCEPT

# 4. Vygenerovani SSH klice, pokud jeste neexistuje
if [ ! -f "$SSH_KEY_PUB" ]; then
  ssh-keygen -t ed25519 -N "" -f "$SSH_KEY_PRIV"
fi

# 5. Aktivace SSH Agenta na Proxmox hostiteli a pridani klice
if [ -z "$SSH_AUTH_SOCK" ]; then
  eval "$(ssh-agent -s)"
fi
ssh-add -l | grep -q "$(ssh-keygen -lf "$SSH_KEY_PRIV" | awk '{print $2}')" || ssh-add "$SSH_KEY_PRIV"

# 6. Vytvoreni kontejneru
echo "[+] Vytvarim CT 201 (DDS Node)..."
pct create 201 $TEMPLATE_DEBIAN \
  --hostname dds-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.11/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY_PUB \
  --rootfs ${STORAGE}:20 \
  --memory 1024 --swap 1024 --cores 2 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT 202 (ROS2 / Gazebo Node)..."
pct create 202 $TEMPLATE_UBUNTU \
  --hostname ros2-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.12/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY_PUB \
  --rootfs ${STORAGE}:50 \
  --memory 3072 --swap 2048 --cores 4 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT 203 (5G Gateway Node)..."
pct create 203 $TEMPLATE_UBUNTU \
  --hostname gateway-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.13/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY_PUB \
  --rootfs ${STORAGE}:30 \
  --memory 1536 --swap 1024 --cores 2 --features nesting=1 --unprivileged 0

# Povoleni /dev/net/tun pro Open5GS UPF (ogstun) a UERANSIM (uesimtun0)
grep -q "/dev/net/tun" /etc/pve/lxc/203.conf || \
  printf "\nlxc.cgroup2.devices.allow: c 10:200 rwm\nlxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file\n" >> /etc/pve/lxc/203.conf

echo "[+] Vytvarim CT 204 (Monitoring Node)..."
pct create 204 $TEMPLATE_DEBIAN \
  --hostname monitor-node \
  --password "$ROOT_PASS" \
  --net0 name=eth0,bridge=vmbr20,ip=192.168.20.14/24,gw=192.168.20.1 \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys $SSH_KEY_PUB \
  --rootfs ${STORAGE}:20 \
  --memory 2048 --swap 1024 --cores 1 --features nesting=1 --unprivileged 0

# 7. Spusteni kontejneru a predkonfigurace GitHub known_hosts
echo "[+] Spoustim vsechny kontejnery..."
for ID in 201 202 203 204; do
  pct start $ID
  # Predvyplneni otisku GitHubu do kontejneru pro klonovani
  pct exec $ID -- mkdir -p -m 0700 /root/.ssh
  pct exec $ID -- bash -c "ssh-keyscan -H github.com >> /root/.ssh/known_hosts 2>/dev/null" || true
done

# 8. Aktualizace inventory.ini s ForwardAgent=yes pro Ansible
cat << 'INVENTORY' > /root/5gddstestbed/inventory.ini
[all:vars]
ansible_user=root
ansible_ssh_common_args='-o StrictHostKeyChecking=no -o ForwardAgent=yes'

[dds_nodes]
dds-node      ansible_host=192.168.20.11 node_ip=192.168.20.11 ct_id=201

[ros2_nodes]
ros2-node     ansible_host=192.168.20.12 node_ip=192.168.20.12 ct_id=202

[gateway_nodes]
gateway-node  ansible_host=192.168.20.13 node_ip=192.168.20.13 ct_id=203

[monitoring_nodes]
monitor-node  ansible_host=192.168.20.14 node_ip=192.168.20.14 ct_id=204
INVENTORY

echo "[+] Hotovo! Kontejnery 201–204 bezi a SSH Agent Forwarding pro Ansible je pripraven."
