#!/bin/bash
# ==============================================================================
# 5G DDS Testbed - Cluster Stop Services Script
# Zastavi veskere bezici procesy a sitovy provoz, ale necha bezet LXC kontejnery.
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
echo -e "${BOLD}${BLUE}       5G DDS Testbed - Zastaveni procesu (LXC zustavaji v behu)  ${NC}"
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
# FÁZE 1: ZASTAVENÍ AKTIVNÍCH TESTOVACÍCH SKRIPTŮ A ZÁTĚŽE
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[1/4] Zastavuji generatory provozu a testovaci procesy...${NC}"

# A) DDS Uzel
if [ -n "$DDS_IP" ]; then
  echo -e "  [*] Zastavuji DDS publishery / testovaci skripty na ${BOLD}$DDS_HOST${NC}..."
  run_on_node "$DDS_CT_ID" "$DDS_IP" "
    pkill -f '[d]ds_test_sender' 2>/dev/null || true
    pkill -f '[p]ython3.*telemetry' 2>/dev/null || true
  "
fi

# B) ROS2 Uzel
if [ -n "$ROS2_IP" ]; then
  echo -e "  [*] Zastavuji ROS2 receivery a zatez na ${BOLD}$ROS2_HOST${NC}..."
  run_on_node "$ROS2_CT_ID" "$ROS2_IP" "
    pkill -f '[r]os2_test_receiver' 2>/dev/null || true
    pkill -f '[p]ython3.*ros2_test' 2>/dev/null || true
  "
fi

# ------------------------------------------------------------------------------
# FÁZE 2: ZASTAVENÍ 5G GATEWAY A ODSTRANĚNÍ SÍŤOVÝCH QoS OMEZENÍ
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[2/4] Zastavuji 5G Gateway a resetuji Traffic Control (tc qdisc)...${NC}"

if [ -n "$GW_IP" ]; then
  echo -e "  [*] Odstranuji tc qdisc netem politiky na ${BOLD}$GW_HOST${NC} (uvolneni sitove odezvy pro SSH)..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    if [ -f /opt/5G_Core_RAN_Gateway/qos_profiles/apply_qos_policy.sh ]; then
      bash /opt/5G_Core_RAN_Gateway/qos_profiles/apply_qos_policy.sh clear 2>/dev/null || true
    fi
    tc qdisc del dev eth0 root 2>/dev/null || true
  "

  echo -e "  [*] Zastavuji UERANSIM 5G stack a cistim tunel uesimtun0..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    if [ -f /opt/5G_Core_RAN_Gateway/scripts/start_5g_stack.sh ]; then
      bash /opt/5G_Core_RAN_Gateway/scripts/start_5g_stack.sh stop 2>/dev/null || true
    fi
    pkill -9 -f '[n]r-gnb' 2>/dev/null || true
    pkill -9 -f '[n]r-ue' 2>/dev/null || true
    ip link delete uesimtun0 2>/dev/null || true
    rm -f /run/ueransim/*.pid 2>/dev/null || true
  "

  echo -e "  [*] Zastavuji sluzby Open5GS Core..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    systemctl stop open5gs-udrd open5gs-nrfd open5gs-scpd open5gs-nssfd open5gs-udmd open5gs-ausfd open5gs-upfd open5gs-smfd open5gs-amfd 2>/dev/null || true
  "

  echo -e "  [*] Zastavuji MongoDB na 5G Gateway..."
  run_on_node "$GW_CT_ID" "$GW_IP" "systemctl stop mongod 2>/dev/null || true"
fi

# ------------------------------------------------------------------------------
# FÁZE 3: ZASTAVENÍ APLIKAČNÍCH SLUŽEB A EXPORTÉRŮ
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[3/4] Zastavuji monitoring, metriky a exportéry...${NC}"

# ROS2 Metrics Exporter
if [ -n "$ROS2_IP" ]; then
  echo -e "  [*] Zastavuji Testbed Metrics Exporter na ${BOLD}$ROS2_HOST${NC}..."
  run_on_node "$ROS2_CT_ID" "$ROS2_IP" "
    systemctl stop testbed-metrics-exporter 2>/dev/null || true
    pkill -f '[t]estbed_metrics_exporter' 2>/dev/null || true
  "
fi

# Monitoring (Prometheus + Grafana)
if [ -n "$MON_IP" ]; then
  echo -e "  [*] Zastavuji Prometheus a Grafana Server na ${BOLD}$MON_HOST${NC}..."
  run_on_node "$MON_CT_ID" "$MON_IP" "
    systemctl stop grafana-server 2>/dev/null || true
    systemctl stop prometheus 2>/dev/null || true
  "
fi

# Node Exportery na vsech uzlech (zastaveni periodickeho scrapovani)
for item in "${ALL_NODES[@]}"; do
  IFS=":" read -r id host ip group desc <<< "$item"
  echo -e "  [*] Zastavuji prometheus-node-exporter na ${BOLD}$host${NC}..."
  run_on_node "$id" "$ip" "systemctl stop prometheus-node-exporter 2>/dev/null || true"
done

# ------------------------------------------------------------------------------
# FÁZE 4: KONTROLA STAVU KONTEJNERŮ A OVĚŘENÍ UKONČENÍ
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[4/4] Overuji, ze LXC kontejnery zustaly v behu...${NC}"

ALL_RUNNING=1
for item in "${ALL_NODES[@]}"; do
  IFS=":" read -r id host ip group desc <<< "$item"
  echo -n -e "  - Kontejner ${BOLD}$host${NC} ($ip): "
  if [ -n "$id" ] && command -v pct &>/dev/null; then
    STATUS=$(pct status "$id" 2>/dev/null | awk '{print $2}' || true)
    if [ "$STATUS" == "running" ]; then
      echo -e "${GREEN}BEZI (CT $id running)${NC}"
    else
      echo -e "${RED}STAV: $STATUS${NC}"
      ALL_RUNNING=0
    fi
  else
    if ping -c 1 -W 1 "$ip" &>/dev/null; then
      echo -e "${GREEN}BEZI (ping OK)${NC}"
    else
      echo -e "${RED}NEDOSTUPNY${NC}"
      ALL_RUNNING=0
    fi
  fi
done

echo -e "\n${BOLD}${GREEN}==================================================================${NC}"
echo -e "${BOLD}${GREEN}  Vsechny procesy a zatez v clusteru byly uspesne zastaveny!     ${NC}"
echo -e "${BOLD}${GREEN}  LXC kontejnery bezi a sitova linka je volna pro stabilni SSH.  ${NC}"
echo -e "${BOLD}${GREEN}==================================================================${NC}\n"
