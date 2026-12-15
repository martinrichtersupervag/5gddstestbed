#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="${1:-$SCRIPT_DIR/proxmox.host.ini}"

if [ ! -f "$CONFIG_FILE" ]; then
  echo "[!] Konfiguracni soubor $CONFIG_FILE nebyl nalezen!" >&2
  exit 1
fi

get_ini_value() {
  local key="$1"
  grep -E "^[[:space:]]*${key}[[:space:]]*=" "$CONFIG_FILE" \
    | head -n 1 \
    | cut -d'=' -f2- \
    | tr -d '\r' \
    | sed 's/^[[:space:]]*//;s/[[:space:]]*$//'
}

PROXMOX_HOST="$(get_ini_value proxmox_host)"
PROXMOX_USER="$(get_ini_value proxmox_user)"
REMOTE_DIR="$(get_ini_value remote_dir)"
CT_IDS="$(get_ini_value ct_ids)"

PROXMOX_USER="${PROXMOX_USER:-root}"
REMOTE_DIR="${REMOTE_DIR:-/root/5gddstestbed}"
CT_IDS="${CT_IDS:-201 202 203 204}"

if [ -z "$PROXMOX_HOST" ]; then
  echo "[!] V $CONFIG_FILE chybi hodnota proxmox_host!" >&2
  exit 1
fi

echo "=================================================="
echo "[+] Spoustim cluster na Proxmoxu ($PROXMOX_USER@$PROXMOX_HOST)..."
echo "=================================================="

ssh -o StrictHostKeyChecking=accept-new "${PROXMOX_USER}@${PROXMOX_HOST}" bash -s -- "$REMOTE_DIR" "$CT_IDS" <<'EOF'
set -e
REMOTE_DIR="$1"
CT_IDS="$2"

for ID in $CT_IDS; do
  STATUS="$(pct status "$ID" 2>/dev/null | awk '{print $2}' || true)"
  if [ "$STATUS" = "running" ]; then
    echo "[=] CT $ID uz bezi."
  else
    echo "[+] Spoustim CT $ID..."
    pct start "$ID"
  fi
done

echo "[+] Cekam 5s na nabehnuti sitovych rozhrani v kontejnerech..."
sleep 5

if [ -x "$REMOTE_DIR/start_cluster.sh" ]; then
  echo "[+] Spoustim sluzby uvnitr clusteru ($REMOTE_DIR/start_cluster.sh)..."
  cd "$REMOTE_DIR"
  ./start_cluster.sh
else
  echo "[i] Skript $REMOTE_DIR/start_cluster.sh nebyl nalezen, spoustim pouze LXC kontejnery."
fi

if command -v iptables >/dev/null 2>&1; then
  for CHAIN in PREROUTING OUTPUT; do
    iptables -t nat -C "$CHAIN" -d 192.168.0.233/32 -p tcp -m tcp --dport 9101 -j DNAT --to-destination 192.168.20.12:9101 2>/dev/null || \
      iptables -t nat -A "$CHAIN" -d 192.168.0.233/32 -p tcp -m tcp --dport 9101 -j DNAT --to-destination 192.168.20.12:9101
  done
fi

echo "[+] Aktualni stav kontejneru:"
pct list | grep -E "^(VMID|$(echo "$CT_IDS" | tr ' ' '|'))[[:space:]]" || pct list
EOF

echo "=================================================="
echo "[+] Spusteni clusteru bylo dokonceno."
echo "=================================================="
