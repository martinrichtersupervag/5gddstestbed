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
echo "[+] Zastavuji cluster na Proxmoxu ($PROXMOX_USER@$PROXMOX_HOST)..."
echo "=================================================="

ssh -o StrictHostKeyChecking=accept-new "${PROXMOX_USER}@${PROXMOX_HOST}" bash -s -- "$REMOTE_DIR" "$CT_IDS" <<'EOF'
set -e
REMOTE_DIR="$1"
CT_IDS="$2"

if [ -x "$REMOTE_DIR/stop_cluster.sh" ]; then
  echo "[+] Zastavuji sluzby uvnitr clusteru ($REMOTE_DIR/stop_cluster.sh)..."
  (cd "$REMOTE_DIR" && ./stop_cluster.sh) || true
fi

for ID in $CT_IDS; do
  STATUS="$(pct status "$ID" 2>/dev/null | awk '{print $2}' || true)"
  if [ "$STATUS" = "stopped" ]; then
    echo "[=] CT $ID je jiz zastaven."
  else
    echo "[+] Zastavuji CT $ID..."
    pct stop "$ID" 2>/dev/null || true
  fi
done

echo "[+] Aktualni stav kontejneru:"
pct list | grep -E "^(VMID|$(echo "$CT_IDS" | tr ' ' '|'))[[:space:]]" || pct list
EOF

echo "=================================================="
echo "[+] Zastaveni clusteru bylo dokonceno."
echo "=================================================="
