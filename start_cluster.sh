#!/bin/bash
# ==============================================================================
# 5G DDS Testbed - Cluster Start Services Script
# Nastartuje vsechny sluzby a procesy BEZ rebootu LXC kontejneru.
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
echo -e "${BOLD}${BLUE}       5G DDS Testbed - Spusteni sluzeb (bez rebootu LXC)         ${NC}"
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
# FÁZE 1: KONTROLA BĚHU LXC KONTEJNERŮ A SÍTĚ (BEZ REBOOTU)
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[1/5] Kontrola behu LXC kontejneru a sitove konektivity...${NC}"

if command -v pct &>/dev/null; then
  for item in "${ALL_NODES[@]}"; do
    IFS=":" read -r id host ip group desc <<< "$item"
    if [ -n "$id" ] && pct status "$id" &>/dev/null; then
      STATUS=$(pct status "$id" 2>/dev/null | awk '{print $2}')
      if [ "$STATUS" != "running" ]; then
        echo -e "  [*] Kontejner CT ${BOLD}$id ($host)${NC} nestoji, spoustim..."
        pct start "$id"
      else
        echo -e "  [+] Kontejner CT ${BOLD}$id ($host)${NC} jiz bezi (reboot neni potreba)."
      fi
    fi
  done
fi

for item in "${ALL_NODES[@]}"; do
  IFS=":" read -r id host ip group desc <<< "$item"
  echo -n -e "  [*] Overuji spojeni s $host ($ip)... "
  READY=0
  for i in {1..20}; do
    if ping -c 1 -W 1 "$ip" &>/dev/null; then
      if nc -z -w 1 "$ip" 22 2>/dev/null || ssh -o StrictHostKeyChecking=no -o ConnectTimeout=1 -o BatchMode=yes root@"$ip" "true" 2>/dev/null; then
        READY=1
        break
      fi
    fi
    sleep 1
  done

  if [ $READY -eq 1 ]; then
    echo -e "${GREEN}ONLINE${NC}"
  else
    echo -e "${RED}TIMEOUT (uzel neodpovida)${NC}"
  fi
done

# ------------------------------------------------------------------------------
# FÁZE 2: SPUŠTĚNÍ NODE EXPORTERŮ NA VŠECH UZLECH
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[2/5] Spoustim zakladni metriky (prometheus-node-exporter)...${NC}"

for item in "${ALL_NODES[@]}"; do
  IFS=":" read -r id host ip group desc <<< "$item"
  echo -e "  [*] $host: Start prometheus-node-exporter..."
  run_on_node "$id" "$ip" "systemctl restart prometheus-node-exporter 2>/dev/null || true"
done

# ------------------------------------------------------------------------------
# FÁZE 3: SPUŠTĚNÍ 5G GATEWAY (Open5GS + UERANSIM + QoS)
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[3/5] Startuji 5G Core, UERANSIM a aplikuji QoS politiku...${NC}"

if [ -n "$GW_IP" ]; then
  echo -e "  ${BOLD}[Gateway Node: $GW_HOST ($GW_IP)]${NC}"
  echo -e "  [*] Zapinam IP forwarding v jadre..."
  run_on_node "$GW_CT_ID" "$GW_IP" "sysctl -w net.ipv4.ip_forward=1 >/dev/null"

  echo -e "  [*] Startuji MongoDB pro Open5GS..."
  run_on_node "$GW_CT_ID" "$GW_IP" "systemctl restart mongod"

  echo -e "  [*] Startuji Open5GS Core sluzby..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    systemctl restart open5gs-udrd open5gs-nrfd open5gs-scpd open5gs-nssfd open5gs-udmd open5gs-ausfd open5gs-upfd open5gs-smfd open5gs-amfd 2>/dev/null || \
    systemctl restart open5gs-amfd open5gs-smfd open5gs-upfd open5gs-nrfd 2>/dev/null || true
  "

  sleep 2

  echo -e "  [*] Nastavuji smerovani 5G Gateway..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    if [ -f /opt/5G_Core_RAN_Gateway/routing/setup_gateway.sh ]; then
      bash /opt/5G_Core_RAN_Gateway/routing/setup_gateway.sh 2>/dev/null || true
    fi
  "

  echo -e "  [*] Ukoncuji pripadne stare instance UERANSIM a resetuji tunel..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    pkill -9 -f '[n]r-gnb' 2>/dev/null || true
    pkill -9 -f '[n]r-ue' 2>/dev/null || true
    ip link delete uesimtun0 2>/dev/null || true
    rm -f /run/ueransim/*.pid 2>/dev/null || true
  "

  echo -e "  [*] Spoustim UERANSIM 5G Stack (gNodeB a UE)..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    if [ -f /opt/5G_Core_RAN_Gateway/scripts/start_5g_stack.sh ]; then
      bash /opt/5G_Core_RAN_Gateway/scripts/start_5g_stack.sh start
    elif [ -f /root/5gddstestbed/scripts/start_5g_stack.sh ]; then
      bash /root/5gddstestbed/scripts/start_5g_stack.sh
    elif [ -x /opt/ueransim/build/nr-gnb ] && [ -x /opt/ueransim/build/nr-ue ]; then
      /opt/ueransim/build/nr-gnb -c /etc/5g_gateway/ueransim/gnb.yaml > /var/log/gnb.log 2>&1 &
      sleep 2
      /opt/ueransim/build/nr-ue -c /etc/5g_gateway/ueransim/ue.yaml > /var/log/ue.log 2>&1 &
      sleep 2
    fi
  "

  echo -e "  [*] Aplikuji QoS politiku pro URLLC kanal..."
  run_on_node "$GW_CT_ID" "$GW_IP" "
    if [ -f /opt/5G_Core_RAN_Gateway/qos_profiles/apply_qos_policy.sh ]; then
      bash /opt/5G_Core_RAN_Gateway/qos_profiles/apply_qos_policy.sh urllc -i eth0 2>/dev/null || true
    fi
  "
fi

# ------------------------------------------------------------------------------
# FÁZE 4: SPUŠTĚNÍ ROS2 EVALUATORU, MONITORINGU A DDS
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[4/5] Spoustim aplikacni sluzby (ROS2, Monitoring, DDS)...${NC}"

# A) ROS2 Node
if [ -n "$ROS2_IP" ]; then
  echo -e "  ${BOLD}[ROS2 Node: $ROS2_HOST ($ROS2_IP)]${NC}"
  echo -e "  [*] Startuji Testbed Metrics & Topics Exporter (port 9101)..."
  run_on_node "$ROS2_CT_ID" "$ROS2_IP" "
    systemctl daemon-reload 2>/dev/null || true
    systemctl enable --now testbed-metrics-exporter 2>/dev/null || true
    systemctl restart testbed-metrics-exporter 2>/dev/null || \
    (pkill -f '[t]estbed_metrics_exporter' 2>/dev/null || true; nohup python3 /usr/local/bin/testbed_metrics_exporter.py > /var/log/testbed_exporter.log 2>&1 &)
  "
fi

# B) Monitoring Node
if [ -n "$MON_IP" ]; then
  echo -e "\n  ${BOLD}[Monitoring Node: $MON_HOST ($MON_IP)]${NC}"

  # Obnova plne konfigurace dashboardu a Prometheus (pokud byl predchozi beh v mene narocnem rezimu)
  if [ -f "$SCRIPT_DIR/files/prometheus_full.yml" ]; then
    if [ -n "$MON_CT_ID" ] && command -v pct &>/dev/null && pct status "$MON_CT_ID" &>/dev/null; then
      pct push "$MON_CT_ID" "$SCRIPT_DIR/files/prometheus_full.yml" /etc/prometheus/prometheus.yml
      [ -f "$SCRIPT_DIR/files/grafana_status_dashboard.json" ] && pct push "$MON_CT_ID" "$SCRIPT_DIR/files/grafana_status_dashboard.json" /var/lib/grafana/dashboards/dds_status.json
      [ -f "$SCRIPT_DIR/files/grafana_resource_dashboard.json" ] && pct push "$MON_CT_ID" "$SCRIPT_DIR/files/grafana_resource_dashboard.json" /var/lib/grafana/dashboards/dds_resources.json
      [ -f "$SCRIPT_DIR/files/grafana_network_dashboard.json" ] && pct push "$MON_CT_ID" "$SCRIPT_DIR/files/grafana_network_dashboard.json" /var/lib/grafana/dashboards/dds_network.json
      pct exec "$MON_CT_ID" -- bash -c "
        rm -f /var/lib/grafana/dashboards/*.disabled 2>/dev/null || true
        chown -R grafana:grafana /var/lib/grafana/dashboards 2>/dev/null || true
      "
    else
      scp -o StrictHostKeyChecking=no "$SCRIPT_DIR/files/prometheus_full.yml" root@"$MON_IP":/etc/prometheus/prometheus.yml
      [ -f "$SCRIPT_DIR/files/grafana_status_dashboard.json" ] && scp -o StrictHostKeyChecking=no "$SCRIPT_DIR/files/grafana_status_dashboard.json" root@"$MON_IP":/var/lib/grafana/dashboards/dds_status.json
      [ -f "$SCRIPT_DIR/files/grafana_resource_dashboard.json" ] && scp -o StrictHostKeyChecking=no "$SCRIPT_DIR/files/grafana_resource_dashboard.json" root@"$MON_IP":/var/lib/grafana/dashboards/dds_resources.json
      [ -f "$SCRIPT_DIR/files/grafana_network_dashboard.json" ] && scp -o StrictHostKeyChecking=no "$SCRIPT_DIR/files/grafana_network_dashboard.json" root@"$MON_IP":/var/lib/grafana/dashboards/dds_network.json
      ssh -o StrictHostKeyChecking=no root@"$MON_IP" "
        rm -f /var/lib/grafana/dashboards/*.disabled 2>/dev/null || true
        chown -R grafana:grafana /var/lib/grafana/dashboards 2>/dev/null || true
      "
    fi
  fi

  echo -e "  [*] Startuji Prometheus (port 9090)..."
  run_on_node "$MON_CT_ID" "$MON_IP" "systemctl enable --now prometheus && systemctl restart prometheus"

  echo -e "  [*] Startuji Grafana Server (port 3000)..."
  run_on_node "$MON_CT_ID" "$MON_IP" "systemctl enable --now grafana-server && systemctl restart grafana-server"

  # NAT forwarding pravidla na hostiteli (192.168.0.233 -> $MON_IP)
  if command -v iptables &>/dev/null; then
    iptables -t nat -C PREROUTING -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination "$MON_IP:3000" 2>/dev/null || \
      iptables -t nat -A PREROUTING -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination "$MON_IP:3000"
    iptables -t nat -C OUTPUT -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination "$MON_IP:3000" 2>/dev/null || \
      iptables -t nat -A OUTPUT -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination "$MON_IP:3000"

    iptables -t nat -C PREROUTING -d 192.168.0.233/32 -p tcp -m tcp --dport 9090 -j DNAT --to-destination "$MON_IP:9090" 2>/dev/null || \
      iptables -t nat -A PREROUTING -d 192.168.0.233/32 -p tcp -m tcp --dport 9090 -j DNAT --to-destination "$MON_IP:9090"
    iptables -t nat -C OUTPUT -d 192.168.0.233/32 -p tcp -m tcp --dport 9090 -j DNAT --to-destination "$MON_IP:9090" 2>/dev/null || \
      iptables -t nat -A OUTPUT -d 192.168.0.233/32 -p tcp -m tcp --dport 9090 -j DNAT --to-destination "$MON_IP:9090"
  fi
fi

# C) DDS Node
if [ -n "$DDS_IP" ]; then
  echo -e "\n  ${BOLD}[DDS Node: $DDS_HOST ($DDS_IP)]${NC}"
  echo -e "  [*] Kontrola konfigurace CycloneDDS..."
  run_on_node "$DDS_CT_ID" "$DDS_IP" "
    if [ -n '$ROS2_IP' ] && [ -n '$GW_IP' ]; then
      ip route replace '$ROS2_IP/32' via '$GW_IP' dev eth0 2>/dev/null || true
    fi
    ls -l /etc/cyclonedds.xml 2>/dev/null || true
  "
fi

# ------------------------------------------------------------------------------
# FÁZE 5: KONTROLA ZDRAVÍ SLUŽEB A METRIK (HEALTH CHECK)
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[5/5] Kontrola zdravi sluzeb (Health Check)...${NC}"

if [ -n "$MON_IP" ]; then
  echo -n -e "  [*] Cekam na inicializaci Grafana web serveru... "
  GRAFANA_READY=0
  for i in {1..40}; do
    if nc -z -w 1 "$MON_IP" 3000 2>/dev/null; then
      echo -e "${GREEN}OK${NC}"
      GRAFANA_READY=1
      break
    fi
    echo -n "."
    sleep 1
  done
  if [ $GRAFANA_READY -eq 0 ]; then
    echo -e "${YELLOW}STALE SE SPOUSTI (overte pozdeji)${NC}"
  fi
fi

check_service() {
  local name="$1"
  local target="$2"
  local port="$3"

  [ -z "$target" ] && return 0

  echo -n -e "  - ${name} (${target}:${port}): "
  if nc -z -w 2 "$target" "$port" 2>/dev/null; then
    echo -e "${GREEN}BEZI (OK)${NC}"
  else
    echo -e "${RED}NEDOSTUPNY${NC}"
  fi
}

for item in "${ALL_NODES[@]}"; do
  IFS=":" read -r id host ip group desc <<< "$item"
  check_service "Node Exporter $host" "$ip" "9100"
done

if [ -n "$ROS2_IP" ]; then
  check_service "Testbed Exporter $ROS2_HOST" "$ROS2_IP" "9101"
fi

if [ -n "$MON_IP" ]; then
  check_service "Prometheus TSDB $MON_HOST" "$MON_IP" "9090"
  check_service "Grafana Server $MON_HOST" "$MON_IP" "3000"
  check_service "Grafana Host Web (192.168.0.233)" "192.168.0.233" "3000"
fi

if [ -n "$GW_IP" ]; then
  echo -n -e "  - 5G Tunel uesimtun0 ($GW_HOST): "
  if run_on_node "$GW_CT_ID" "$GW_IP" "ip addr show uesimtun0 2>/dev/null | grep -q 'inet '" 2>/dev/null; then
    echo -e "${GREEN}AKTIVNI (OK)${NC}"
  else
    echo -e "${YELLOW}CEKA NA SPOJENI (nebo inicializaci UE)${NC}"
  fi
fi

echo -e "\n${BOLD}${GREEN}==================================================================${NC}"
echo -e "${BOLD}${GREEN}       Spusteni clusteru a vsech procesu bylo dokonceno!         ${NC}"
echo -e "${BOLD}${GREEN}==================================================================${NC}"
if [ -n "$MON_IP" ]; then
  echo -e "Grafana Resource Tables: ${CYAN}http://192.168.0.233:3000/d/dds_resources_01/5g-dds-testbed-resource-tables${NC}"
  echo -e "Grafana Network Traffic: ${CYAN}http://192.168.0.233:3000/d/dds_network_01/5g-dds-testbed-network-traffic${NC}"
  echo -e "Grafana Overview:        ${CYAN}http://192.168.0.233:3000/d/dds_status_01/5g-dds-testbed-status-overview${NC}"
  echo -e "Prometheus UI:           ${CYAN}http://${MON_IP}:9090${NC}"
fi
if [ -n "$ROS2_IP" ]; then
  echo -e "Evaluator Metrics: ${CYAN}http://${ROS2_IP}:9101/metrics${NC}"
fi
echo ""
