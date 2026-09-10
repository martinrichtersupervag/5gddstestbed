#!/bin/bash
# ==============================================================================
# 5G DDS Testbed - Cluster Start (Lightweight / Základní Grafana)
# Nastartuje cluster v odlehcenem rezimu bez zbytecne monitoring zateze:
# - Grafana a Prometheus bezi pouze pro zakladni prehled (Evaluator node)
# - prometheus-node-exporter bezi POUZE na ROS2 uzlu (Node 2)
# - DDS uzel a 5G Gateway nemaji spusteny zadny exporter (neomezuje provoz)
# - testbed-metrics-exporter s ping smyckami je deaktivovan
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
echo -e "${BOLD}${BLUE}  5G DDS Testbed - Odlehceny start (Zadny overhead na 5G a DDS)  ${NC}"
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
# FÁZE 2: ODLEHČENÉ METRIKY - POUZE ROS2 UZEL (OSTATNÍ VYPNUTY)
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[2/5] Konfigurace zakladnich metrik (bez omezovani provozu)...${NC}"

# A) ROS2 uzel - spoustime node-exporter pro zakladni prehled CPU/RAM/eth0
if [ -n "$ROS2_IP" ]; then
  echo -e "  [*] ${BOLD}$ROS2_HOST ($ROS2_IP)${NC}: Start prometheus-node-exporter (pouze evaluator)..."
  run_on_node "$ROS2_CT_ID" "$ROS2_IP" "systemctl restart prometheus-node-exporter 2>/dev/null || true"
fi

# B) Ostatni uzly (DDS, Gateway, Monitor) - node-exporter VYPNUT pro nulovy overhead
for item in "${ALL_NODES[@]}"; do
  IFS=":" read -r id host ip group desc <<< "$item"
  if [ "$host" != "$ROS2_HOST" ]; then
    echo -e "  [+] ${BOLD}$host ($ip)${NC}: prometheus-node-exporter VYPNUT (setri CPU a neomezuje provoz)"
    run_on_node "$id" "$ip" "systemctl stop prometheus-node-exporter 2>/dev/null || true"
  fi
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
# FÁZE 4: APLIKAČNÍ SLUŽBY A ZÁKLADNÍ GRAFANA MONITORING
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[4/5] Spoustim aplikacni sluzby a zakladni Grafanu...${NC}"

# A) ROS2 Node - testbed-metrics-exporter je explicitne vypnut (zadne ICMP ping smycky)
if [ -n "$ROS2_IP" ]; then
  echo -e "  ${BOLD}[ROS2 Node: $ROS2_HOST ($ROS2_IP)]${NC}"
  echo -e "  [+] Zastavuji testbed-metrics-exporter (zadne testovaci pingy, cisty sitovy kanal)..."
  run_on_node "$ROS2_CT_ID" "$ROS2_IP" "
    systemctl stop testbed-metrics-exporter 2>/dev/null || true
    pkill -f '[t]estbed_metrics_exporter' 2>/dev/null || true
  "
fi

# B) Monitoring Node - Prometheus se scrape konfiguraci pouze pro ROS2 a zakladni dashboard
if [ -n "$MON_IP" ]; then
  echo -e "\n  ${BOLD}[Monitoring Node: $MON_HOST ($MON_IP)]${NC}"
  echo -e "  [*] Konfiguruji Prometheus pouze pro ROS2 uzel (nulovy scrape provoz na 5G/DDS)..."
  
  MIN_PROM_CONF="global:
  scrape_interval: 2s
  evaluation_interval: 2s

scrape_configs:
  - job_name: \"ros2_evaluator_metrics\"
    static_configs:
      - targets: [\"${ROS2_IP}:9100\"]
        labels:
          node: \"${ROS2_HOST}\"
          role: \"ROS2 / Gazebo Evaluator\"
"

  if [ -n "$MON_CT_ID" ] && command -v pct &>/dev/null && pct status "$MON_CT_ID" &>/dev/null; then
    pct exec "$MON_CT_ID" -- bash -c "cat << 'EOF' > /etc/prometheus/prometheus.yml
$MIN_PROM_CONF
EOF"
  else
    ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 root@"$MON_IP" "cat << 'EOF' > /etc/prometheus/prometheus.yml
$MIN_PROM_CONF
EOF"
  fi

  echo -e "  [*] Nasazuji zakladni prehledovy dashboard v Grafane..."
  if [ -f "$SCRIPT_DIR/files/grafana_status_dashboard_basic.json" ]; then
    if [ -n "$MON_CT_ID" ] && command -v pct &>/dev/null && pct status "$MON_CT_ID" &>/dev/null; then
      pct exec "$MON_CT_ID" -- mkdir -p /var/lib/grafana/dashboards
      pct push "$MON_CT_ID" "$SCRIPT_DIR/files/grafana_status_dashboard_basic.json" /var/lib/grafana/dashboards/dds_status.json
      pct exec "$MON_CT_ID" -- bash -c "
        [ -f /var/lib/grafana/dashboards/dds_network.json ] && mv /var/lib/grafana/dashboards/dds_network.json /var/lib/grafana/dashboards/dds_network.json.disabled || true
        [ -f /var/lib/grafana/dashboards/dds_resources.json ] && mv /var/lib/grafana/dashboards/dds_resources.json /var/lib/grafana/dashboards/dds_resources.json.disabled || true
        chown -R grafana:grafana /var/lib/grafana/dashboards 2>/dev/null || true
      "
    else
      scp -o StrictHostKeyChecking=no "$SCRIPT_DIR/files/grafana_status_dashboard_basic.json" root@"$MON_IP":/var/lib/grafana/dashboards/dds_status.json
      ssh -o StrictHostKeyChecking=no root@"$MON_IP" "
        [ -f /var/lib/grafana/dashboards/dds_network.json ] && mv /var/lib/grafana/dashboards/dds_network.json /var/lib/grafana/dashboards/dds_network.json.disabled || true
        [ -f /var/lib/grafana/dashboards/dds_resources.json ] && mv /var/lib/grafana/dashboards/dds_resources.json /var/lib/grafana/dashboards/dds_resources.json.disabled || true
        chown -R grafana:grafana /var/lib/grafana/dashboards 2>/dev/null || true
      "
    fi
  fi

  echo -e "  [*] Startuji Prometheus (port 9090)..."
  run_on_node "$MON_CT_ID" "$MON_IP" "systemctl enable --now prometheus && systemctl restart prometheus"

  echo -e "  [*] Ujisteni se, ze Grafana Server bezi (port 3000)..."
  run_on_node "$MON_CT_ID" "$MON_IP" "
    if systemctl is-active --quiet grafana-server; then
      systemctl reload grafana-server 2>/dev/null || true
    else
      systemctl enable --now grafana-server
    fi
  "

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
  for i in {1..60}; do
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

check_service_off() {
  local name="$1"
  local target="$2"
  local port="$3"

  [ -z "$target" ] && return 0

  echo -n -e "  - ${name} (${target}:${port}): "
  if nc -z -w 1 "$target" "$port" 2>/dev/null; then
    echo -e "${YELLOW}POZOR (bezi, ocekavano VYPNUTO)${NC}"
  else
    echo -e "${GREEN}VYPNUTO (OK - zadna zatez)${NC}"
  fi
}

# Overeni, ze Node Exporter bezi POUZE na ROS2 uzlu
if [ -n "$ROS2_IP" ]; then
  check_service "Node Exporter $ROS2_HOST (Evaluator)" "$ROS2_IP" "9100"
fi

if [ -n "$DDS_IP" ]; then
  check_service_off "Node Exporter $DDS_HOST" "$DDS_IP" "9100"
fi

if [ -n "$GW_IP" ]; then
  check_service_off "Node Exporter $GW_HOST" "$GW_IP" "9100"
fi

if [ -n "$ROS2_IP" ]; then
  check_service_off "Testbed Exporter $ROS2_HOST" "$ROS2_IP" "9101"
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
echo -e "${BOLD}${GREEN}       Spusteni clusteru v odlehcenem rezimu dokonceno!          ${NC}"
echo -e "${BOLD}${GREEN}==================================================================${NC}"
if [ -n "$MON_IP" ]; then
  echo -e "Grafana Zakladni Prehled: ${CYAN}http://192.168.0.233:3000/d/dds_status_01/5g-dds-testbed-status${NC}"
  echo -e "Prometheus UI:            ${CYAN}http://${MON_IP}:9090${NC}"
fi
echo -e "Rezim:                    ${GREEN}Zadna zatez monitoringu na 5G Gateway ani DDS uzel${NC}"
echo ""
