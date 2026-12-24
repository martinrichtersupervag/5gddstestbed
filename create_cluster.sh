#!/bin/bash
set -ex

# Podpora dynamickych slotu (SLOT_ID=0..8, vychozi 0 -> CT 201-204, vmbr20, 192.168.20.0/24)
SLOT_ID="${SLOT_ID:-0}"
if [ "$1" = "--slot" ] && [ -n "$2" ]; then
  SLOT_ID="$2"
fi

BRIDGE_NAME="${BRIDGE_NAME:-vmbr$((20 + SLOT_ID))}"
SUBNET_PREFIX="${SUBNET_PREFIX:-192.168.$((20 + SLOT_ID))}"
GW_IP="${SUBNET_PREFIX}.1"
CT_BASE=$((200 + SLOT_ID * 10))
CT_DDS=$((CT_BASE + 1))
CT_ROS2=$((CT_BASE + 2))
CT_GW=$((CT_BASE + 3))
CT_MON=$((CT_BASE + 4))
CT_REG=$((CT_BASE + 5))
HOST_SUFFIX=""
if [ "$SLOT_ID" -gt 0 ]; then
  HOST_SUFFIX="-s${SLOT_ID}"
fi

# Moznost odlehceni RAM (napr. pro 8GB domaci stroj)
DDS_MEM="${DDS_MEM:-1024}"
ROS2_MEM="${ROS2_MEM:-3072}"
GW_MEM="${GW_MEM:-1536}"
MON_MEM="${MON_MEM:-2048}"
REG_MEM="${REG_MEM:-512}"

INVENTORY_OUT="${INVENTORY_OUT:-/root/5gddstestbed/inventory.ini}"

TEMPLATE_UBUNTU="${TEMPLATE_UBUNTU:-local:vztmpl/ubuntu-22.04-standard_22.04-1_amd64.tar.zst}"
TEMPLATE_DEBIAN="${TEMPLATE_DEBIAN:-local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst}"
SSH_KEY_PUB="/root/.ssh/id_ed25519.pub"
SSH_KEY_PRIV="/root/.ssh/id_ed25519"
ROOT_PASS="${ROOT_PASS:-PavlinaRackova}"
STORAGE="${STORAGE:-local-lvm}"

echo "[+] Vytvarim 5Gtestbed Slot ${SLOT_ID}: bridge=${BRIDGE_NAME}, subnet=${SUBNET_PREFIX}.0/24, CT=${CT_DDS}-${CT_MON}"

# 1. Povoleni IPv4 smerovani v jadre
sysctl -w net.ipv4.ip_forward=1
echo "net.ipv4.ip_forward=1" > /etc/sysctl.d/99-ipforward.conf

# 2. Kontrola a vytvoreni sitoveho rozhrani ${BRIDGE_NAME} (pokud neexistuje)
if ! ip link show "$BRIDGE_NAME" >/dev/null 2>&1; then
  echo "[+] Konfiguruji a zapinam rozhrani ${BRIDGE_NAME}..."
  ip link add name "$BRIDGE_NAME" type bridge || true
  ip addr add "${GW_IP}/24" dev "$BRIDGE_NAME" || true
  ip link set dev "$BRIDGE_NAME" up
fi

# 3. Nastaveni NAT (maskarady) a firewallovych pravidel pro pristup k internetu
EXT_IF="$(ip route show default | awk '/default/ {print $5; exit}')"
EXT_IF="${EXT_IF:-vmbr0}"
iptables -t nat -C POSTROUTING -s "${SUBNET_PREFIX}.0/24" -o "$EXT_IF" -j MASQUERADE 2>/dev/null || \
  iptables -t nat -A POSTROUTING -s "${SUBNET_PREFIX}.0/24" -o "$EXT_IF" -j MASQUERADE

iptables -C FORWARD -i "$BRIDGE_NAME" -j ACCEPT 2>/dev/null || \
  iptables -A FORWARD -i "$BRIDGE_NAME" -j ACCEPT

iptables -C FORWARD -o "$BRIDGE_NAME" -m state --state RELATED,ESTABLISHED 2>/dev/null || \
  iptables -A FORWARD -o "$BRIDGE_NAME" -m state --state RELATED,ESTABLISHED -j ACCEPT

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
echo "[+] Vytvarim CT ${CT_DDS} (DDS Node)..."
pct create "$CT_DDS" "$TEMPLATE_DEBIAN" \
  --hostname "dds-node${HOST_SUFFIX}" \
  --password "$ROOT_PASS" \
  --net0 "name=eth0,bridge=${BRIDGE_NAME},ip=${SUBNET_PREFIX}.11/24,gw=${GW_IP}" \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys "$SSH_KEY_PUB" \
  --rootfs "${STORAGE}:20" \
  --memory "$DDS_MEM" --swap 1024 --cores 2 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT ${CT_ROS2} (ROS2 / Gazebo Node)..."
pct create "$CT_ROS2" "$TEMPLATE_UBUNTU" \
  --hostname "ros2-node${HOST_SUFFIX}" \
  --password "$ROOT_PASS" \
  --net0 "name=eth0,bridge=${BRIDGE_NAME},ip=${SUBNET_PREFIX}.12/24,gw=${GW_IP}" \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys "$SSH_KEY_PUB" \
  --rootfs "${STORAGE}:50" \
  --memory "$ROS2_MEM" --swap 2048 --cores 4 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT ${CT_GW} (5G Gateway Node)..."
pct create "$CT_GW" "$TEMPLATE_UBUNTU" \
  --hostname "gateway-node${HOST_SUFFIX}" \
  --password "$ROOT_PASS" \
  --net0 "name=eth0,bridge=${BRIDGE_NAME},ip=${SUBNET_PREFIX}.13/24,gw=${GW_IP}" \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys "$SSH_KEY_PUB" \
  --rootfs "${STORAGE}:30" \
  --memory "$GW_MEM" --swap 1024 --cores 2 --features nesting=1 --unprivileged 0

# Povoleni /dev/net/tun pro Open5GS UPF (ogstun) a UERANSIM (uesimtun0)
grep -q "/dev/net/tun" "/etc/pve/lxc/${CT_GW}.conf" || \
  printf "\nlxc.cgroup2.devices.allow: c 10:200 rwm\nlxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file\n" >> "/etc/pve/lxc/${CT_GW}.conf"

echo "[+] Vytvarim CT ${CT_MON} (Monitoring Node)..."
pct create "$CT_MON" "$TEMPLATE_DEBIAN" \
  --hostname "monitor-node${HOST_SUFFIX}" \
  --password "$ROOT_PASS" \
  --net0 "name=eth0,bridge=${BRIDGE_NAME},ip=${SUBNET_PREFIX}.14/24,gw=${GW_IP}" \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys "$SSH_KEY_PUB" \
  --rootfs "${STORAGE}:20" \
  --memory "$MON_MEM" --swap 1024 --cores 1 --features nesting=1 --unprivileged 0

echo "[+] Vytvarim CT ${CT_REG} (NGVA Registry Node / PCRS)..."
pct create "$CT_REG" "$TEMPLATE_DEBIAN" \
  --hostname "registry-node${HOST_SUFFIX}" \
  --password "$ROOT_PASS" \
  --net0 "name=eth0,bridge=${BRIDGE_NAME},ip=${SUBNET_PREFIX}.15/24,gw=${GW_IP}" \
  --nameserver "1.1.1.1 8.8.8.8" \
  --ssh-public-keys "$SSH_KEY_PUB" \
  --rootfs "${STORAGE}:10" \
  --memory "$REG_MEM" --swap 512 --cores 1 --features nesting=1 --unprivileged 0

# 7. Spusteni kontejneru a predkonfigurace GitHub known_hosts
echo "[+] Spoustim vsechny kontejnery..."
for ID in "$CT_DDS" "$CT_ROS2" "$CT_GW" "$CT_MON" "$CT_REG"; do
  pct start "$ID"
  pct exec "$ID" -- mkdir -p -m 0700 /root/.ssh
  pct exec "$ID" -- bash -c "ssh-keyscan -H github.com >> /root/.ssh/known_hosts 2>/dev/null" || true
done

echo "[+] Cekam na nabehnuti SSH (:22) na vsech 5 uzlech slotu..."
for OCT in 11 12 13 14 15; do
  TIP="${SUBNET_PREFIX}.${OCT}"
  for _ in $(seq 1 40); do
    if timeout 1 bash -c "</dev/tcp/${TIP}/22" 2>/dev/null; then
      break
    fi
    sleep 1
  done
done

# 8. Aktualizace inventory.ini s ForwardAgent=yes pro Ansible
mkdir -p "$(dirname "$INVENTORY_OUT")"
cat << INVENTORY > "$INVENTORY_OUT"
[all:vars]
ansible_user=root
ansible_ssh_common_args='-o StrictHostKeyChecking=no -o ForwardAgent=yes'
slot_id=${SLOT_ID}
bridge_name=${BRIDGE_NAME}
subnet_prefix=${SUBNET_PREFIX}
gateway_ip=${GW_IP}
is_lxc=true

[dds_nodes]
dds-node${HOST_SUFFIX}      ansible_host=${SUBNET_PREFIX}.11 node_ip=${SUBNET_PREFIX}.11 ct_id=${CT_DDS}

[ros2_nodes]
ros2-node${HOST_SUFFIX}     ansible_host=${SUBNET_PREFIX}.12 node_ip=${SUBNET_PREFIX}.12 ct_id=${CT_ROS2}

[gateway_nodes]
gateway-node${HOST_SUFFIX}  ansible_host=${SUBNET_PREFIX}.13 node_ip=${SUBNET_PREFIX}.13 ct_id=${CT_GW}

[monitoring_nodes]
monitor-node${HOST_SUFFIX}  ansible_host=${SUBNET_PREFIX}.14 node_ip=${SUBNET_PREFIX}.14 ct_id=${CT_MON}

[registry_nodes]
registry-node${HOST_SUFFIX} ansible_host=${SUBNET_PREFIX}.15 node_ip=${SUBNET_PREFIX}.15 ct_id=${CT_REG}
INVENTORY

echo "[+] Hotovo! Kontejnery ${CT_DDS}-${CT_REG} (Slot ${SLOT_ID}, ${BRIDGE_NAME}) bezi a inventar je v ${INVENTORY_OUT}."
