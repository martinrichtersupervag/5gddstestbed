#!/bin/bash
# ==============================================================================
# 5G DDS Testbed - Cluster Restart & Services Orchestration Script
# Restartuje vsechny LXC kontejnery a nasledne spousti veskere sluzby.
# Konfigurace uzlu se dynamicky nacita z inventory.ini.
# ==============================================================================
set -e

# Barvy pro vystup
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

INVENTORY_PATH="${1:-${INVENTORY_FILE:-inventory.ini}}"

echo -e "${BOLD}${BLUE}==================================================================${NC}"
echo -e "${BOLD}${BLUE}       5G DDS Testbed - Restart clusteru a spusteni sluzeb       ${NC}"
echo -e "${BOLD}${BLUE}==================================================================${NC}"

# Nacteni konfigurace z inventory.ini
if [ ! -f "$SCRIPT_DIR/scripts/load_inventory.sh" ]; then
  echo -e "${RED}[!] Skript scripts/load_inventory.sh nebyl nalezen!${NC}" >&2
  exit 1
fi

source "$SCRIPT_DIR/scripts/load_inventory.sh" "$INVENTORY_PATH"

echo -e "${CYAN}[*] Nactena konfigurace z $INVENTORY_FILE:${NC}"
for item in "${ALL_NODES[@]}"; do
  IFS=":" read -r id host ip group desc <<< "$item"
  ct_display="${id:-N/A}"
  echo -e "    - ${BOLD}$host${NC} (CT: $ct_display, IP: $ip, Skupina: $group) -> $desc"
done

# ------------------------------------------------------------------------------
# FÁZE 1: RESTART VŠECH LXC KONTEJNERŮ
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[1/2] Restartuji LXC kontejnery...${NC}"

if command -v pct &>/dev/null; then
  for item in "${ALL_NODES[@]}"; do
    IFS=":" read -r id host ip group desc <<< "$item"
    if [ -n "$id" ] && pct status "$id" &>/dev/null; then
      echo -e "  [*] Restartuji CT ${BOLD}$id ($host)${NC} pres pct..."
      pct reboot "$id" 2>/dev/null || (pct stop "$id" 2>/dev/null && sleep 1 && pct start "$id")
    else
      echo -e "  ${YELLOW}[!] Kontejner CT $id nebyl nalezen pres pct, zkousim SSH reboot pro $host ($ip)...${NC}"
      ssh -o StrictHostKeyChecking=no -o ConnectTimeout=3 root@"$ip" "reboot" 2>/dev/null || true
    fi
  done
else
  echo -e "  [*] pct neni dostupny na tomto stroji, provadim restart pres SSH..."
  for item in "${ALL_NODES[@]}"; do
    IFS=":" read -r id host ip group desc <<< "$item"
    echo -e "  [*] Zasilam reboot pro $host ($ip)..."
    ssh -o StrictHostKeyChecking=no -o ConnectTimeout=3 root@"$ip" "reboot" 2>/dev/null || true
  done
fi

# Kratke cekani na zacatek rebootu
echo -e "\n${CYAN}[*] Cekam na ukonceni restartu a predavam rizeni start_cluster.sh...${NC}"
sleep 5

# ------------------------------------------------------------------------------
# FÁZE 2: SPOŠTĚNÍ SLUŽEB A HEALTH CHECK PŘES START_CLUSTER.SH
# ------------------------------------------------------------------------------
exec "$SCRIPT_DIR/start_cluster.sh" "$INVENTORY_PATH"
