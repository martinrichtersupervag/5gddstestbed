#!/bin/bash
# ==============================================================================
# 5G DDS Testbed - Cluster Restart & Services Orchestration Script
# Restartuje vsechny LXC kontejnery (201, 202, 203, 204) a spousti veskere sluzby.
# ==============================================================================
set -e

# Barvy pro hezci vystup
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo -e "${BOLD}${BLUE}==================================================================${NC}"
echo -e "${BOLD}${BLUE}       5G DDS Testbed - Restart clusteru a spusteni sluzeb       ${NC}"
echo -e "${BOLD}${BLUE}==================================================================${NC}"

# Seznam kontejneru: ID:Hostname:IP:Popis
NODES=(
  "201:dds-node:192.168.20.11:DDS Base Station"
  "202:ros2-node:192.168.20.12:ROS2 / Gazebo Evaluator"
  "203:gateway-node:192.168.20.13:5G Core & RAN Gateway"
  "204:monitor-node:192.168.20.14:Prometheus & Grafana"
)

# Aktivace SSH Agenta pokud existuje klic
if [ -f "/root/.ssh/id_ed25519" ]; then
  if [ -z "$SSH_AUTH_SOCK" ]; then
    eval "$(ssh-agent -s)" >/dev/null 2>&1 || true
    ssh-add /root/.ssh/id_ed25519 >/dev/null 2>&1 || true
  fi
fi

# Funkce pro bezpecne provedeni prikazu na uzlu (preferuje pct exec, zaloha SSH)
run_on_node() {
  local id="$1"
  local ip="$2"
  local cmd="$3"

  if command -v pct &>/dev/null && pct status "$id" &>/dev/null; then
    pct exec "$id" -- bash -c "$cmd"
  else
    ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 -o BatchMode=yes root@"$ip" "$cmd"
  fi
}

# ------------------------------------------------------------------------------
# FÁZE 1: RESTART VŠECH LXC KONTEJNERŮ
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[1/4] Restartuji LXC kontejnery (201, 202, 203, 204)...${NC}"

if command -v pct &>/dev/null; then
  for item in "${NODES[@]}"; do
    IFS=":" read -r id host ip desc <<< "$item"
    if pct status "$id" &>/dev/null; then
      echo -e "  [*] Restartuji CT ${BOLD}$id ($host)${NC} pres pct..."
      pct reboot "$id" 2>/dev/null || (pct stop "$id" 2>/dev/null && sleep 1 && pct start "$id")
    else
      echo -e "  ${YELLOW}[!] Kontejner CT $id nebyl nalezen pres pct, zkousim SSH reboot...${NC}"
      ssh -o StrictHostKeyChecking=no -o ConnectTimeout=3 root@"$ip" "reboot" 2>/dev/null || true
    fi
  done
else
  echo -e "  [*] pct neni dostupny na tomto stroji, provadim restart pres SSH..."
  for item in "${NODES[@]}"; do
    IFS=":" read -r id host ip desc <<< "$item"
    echo -e "  [*] Zasilam reboot pro $host ($ip)..."
    ssh -o StrictHostKeyChecking=no -o ConnectTimeout=3 root@"$ip" "reboot" 2>/dev/null || true
  done
fi

# ------------------------------------------------------------------------------
# FÁZE 2: ČEKÁNÍ NA NASTARTUJÍCÍ KONTEJNERY A SÍŤ
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[2/4] Cekam na nabehnuti OS a dostupnost site...${NC}"

for item in "${NODES[@]}"; do
  IFS=":" read -r id host ip desc <<< "$item"
  echo -n -e "  [*] Cekam na $host ($ip)... "
  READY=0
  for i in {1..40}; do
    if ping -c 1 -W 1 "$ip" &>/dev/null; then
      # Overeni, ze reaguje SSH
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
    echo -e "${RED}TIMEOUT (uzel neodpovida na SSH)${NC}"
  fi
done

# Kratka prodleva pro dokonceni bootu systemd
sleep 3

# ------------------------------------------------------------------------------
# FÁZE 3: INICIALIZACE A SPUŠTĚNÍ POTŘEBNÝCH PROCESŮ
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[3/4] Spoustim procesy a sluzby na jednotlivych uzlech...${NC}"

# A) Globalni sluzba na vsech uzlech (node exporter)
for item in "${NODES[@]}"; do
  IFS=":" read -r id host ip desc <<< "$item"
  echo -e "  [*] $host: Ujisteni se, ze bezi prometheus-node-exporter..."
  run_on_node "$id" "$ip" "systemctl restart prometheus-node-exporter 2>/dev/null || true"
done

# B) CT 203: 5G Gateway (Open5GS Core + Routing + UERANSIM + QoS)
echo -e "\n  ${BOLD}[CT 203 - 5G Gateway]${NC}"
echo -e "  [*] Zapinam IP forwarding v jadre..."
run_on_node 203 "192.168.20.13" "sysctl -w net.ipv4.ip_forward=1 >/dev/null"

echo -e "  [*] Startuji MongoDB pro Open5GS..."
run_on_node 203 "192.168.20.13" "systemctl restart mongod"

echo -e "  [*] Startuji Open5GS Core sluzby..."
run_on_node 203 "192.168.20.13" "systemctl restart open5gs-udrd open5gs-nrfd open5gs-scpd open5gs-nssfd open5gs-udmd open5gs-ausfd open5gs-upfd open5gs-smfd open5gs-amfd 2>/dev/null || systemctl restart open5gs-amfd open5gs-smfd open5gs-upfd open5gs-nrfd 2>/dev/null || true"

sleep 2

echo -e "  [*] Nastavuji smerovani 5G Gateway..."
run_on_node 203 "192.168.20.13" "
  if [ -f /opt/5G_Core_RAN_Gateway/routing/setup_gateway.sh ]; then
    bash /opt/5G_Core_RAN_Gateway/routing/setup_gateway.sh 2>/dev/null || true
  fi
"

echo -e "  [*] Ukoncuji pripadne stare instance UERANSIM a resetuji tunel..."
run_on_node 203 "192.168.20.13" "
  pkill -9 -f nr-gnb 2>/dev/null || true
  pkill -9 -f nr-ue 2>/dev/null || true
  ip link delete uesimtun0 2>/dev/null || true
  rm -f /run/ueransim/*.pid 2>/dev/null || true
"

echo -e "  [*] Spoustim UERANSIM 5G Stack (gNodeB a UE)..."
run_on_node 203 "192.168.20.13" "
  if [ -f /opt/5G_Core_RAN_Gateway/scripts/start_5g_stack.sh ]; then
    bash /opt/5G_Core_RAN_Gateway/scripts/start_5g_stack.sh >/var/log/5g_stack_startup.log 2>&1 &
  elif [ -f /root/5gddstestbed/scripts/start_5g_stack.sh ]; then
    bash /root/5gddstestbed/scripts/start_5g_stack.sh >/var/log/5g_stack_startup.log 2>&1 &
  elif [ -x /opt/ueransim/build/nr-gnb ] && [ -x /opt/ueransim/build/nr-ue ]; then
    /opt/ueransim/build/nr-gnb -c /etc/5g_gateway/ueransim/gnb.yaml > /var/log/gnb.log 2>&1 &
    sleep 2
    /opt/ueransim/build/nr-ue -c /etc/5g_gateway/ueransim/ue.yaml > /var/log/ue.log 2>&1 &
  fi
"

sleep 3

echo -e "  [*] Aplikuji QoS politiku pro URLLC kanal..."
run_on_node 203 "192.168.20.13" "
  if [ -f /opt/5G_Core_RAN_Gateway/qos_profiles/apply_qos_policy.sh ]; then
    bash /opt/5G_Core_RAN_Gateway/qos_profiles/apply_qos_policy.sh urllc -i eth0 2>/dev/null || true
  fi
"

# C) CT 202: ROS2 / Gazebo Evaluator
echo -e "\n  ${BOLD}[CT 202 - ROS2 Evaluator]${NC}"
echo -e "  [*] Startuji Testbed Metrics & Topics Exporter (port 9101)..."
run_on_node 202 "192.168.20.12" "
  systemctl restart testbed-metrics-exporter 2>/dev/null || \
  (pkill -f testbed_metrics_exporter.py 2>/dev/null || true; nohup python3 /usr/local/bin/testbed_metrics_exporter.py > /var/log/testbed_exporter.log 2>&1 &)
"

# D) CT 204: Monitoring Node (Prometheus + Grafana)
echo -e "\n  ${BOLD}[CT 204 - Monitoring & Grafana]${NC}"
echo -e "  [*] Startuji a povoluji Prometheus (port 9090)..."
run_on_node 204 "192.168.20.14" "systemctl enable --now prometheus && systemctl restart prometheus"

echo -e "  [*] Startuji a povoluji Grafana Server (port 3000)..."
run_on_node 204 "192.168.20.14" "systemctl enable --now grafana-server && systemctl restart grafana-server"

# Zajisteni NAT forwarding pravidel na hostiteli (192.168.0.233:3000 -> 192.168.20.14:3000)
if command -v iptables &>/dev/null; then
  iptables -t nat -C PREROUTING -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination 192.168.20.14:3000 2>/dev/null || \
    iptables -t nat -A PREROUTING -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination 192.168.20.14:3000
  iptables -t nat -C OUTPUT -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination 192.168.20.14:3000 2>/dev/null || \
    iptables -t nat -A OUTPUT -d 192.168.0.233/32 -p tcp -m tcp --dport 3000 -j DNAT --to-destination 192.168.20.14:3000
fi

# E) CT 201: DDS Node
echo -e "\n  ${BOLD}[CT 201 - DDS Node]${NC}"
echo -e "  [*] Kontrola konfigurace CycloneDDS..."
run_on_node 201 "192.168.20.11" "ls -l /etc/cyclonedds.xml 2>/dev/null || true"

# ------------------------------------------------------------------------------
# FÁZE 4: KONTROLA STAVU VŠECH SLUŽEB A METRIK
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[4/4] Kontrola zdravi sluzeb po restartu (Health Check)...${NC}"

# Cekani na inicializaci Grafany (muze trvat 5-10 s)
echo -n -e "  [*] Cekam na inicializaci Grafana web serveru... "
for i in {1..20}; do
  if nc -z -w 1 192.168.20.14 3000 2>/dev/null; then
    echo -e "${GREEN}OK${NC}"
    break
  fi
  sleep 1
done

check_service() {
  local name="$1"
  local target="$2"
  local port="$3"

  echo -n -e "  - ${name} (${target}:${port}): "
  if nc -z -w 2 "$target" "$port" 2>/dev/null; then
    echo -e "${GREEN}BEZI (OK)${NC}"
  else
    echo -e "${RED}NEDOSTUPNY${NC}"
  fi
}

check_service "Node Exporter CT 201" "192.168.20.11" "9100"
check_service "Node Exporter CT 202" "192.168.20.12" "9100"
check_service "Node Exporter CT 203" "192.168.20.13" "9100"
check_service "Node Exporter CT 204" "192.168.20.14" "9100"
check_service "Testbed Exporter CT 202" "192.168.20.12" "9101"
check_service "Prometheus TSDB CT 204" "192.168.20.14" "9090"
check_service "Grafana Server CT 204" "192.168.20.14" "3000"
check_service "Grafana Host Web (192.168.0.233)" "192.168.0.233" "3000"

echo -n -e "  - 5G Tunel uesimtun0 (CT 203): "
if run_on_node 203 "192.168.20.13" "ip addr show uesimtun0 2>/dev/null | grep -q 'inet '" 2>/dev/null; then
  echo -e "${GREEN}AKTIVNI (OK)${NC}"
else
  echo -e "${YELLOW}CEKA NA SPOJENI (nebo inicializaci UE)${NC}"
fi

echo -e "\n${BOLD}${GREEN}==================================================================${NC}"
echo -e "${BOLD}${GREEN}       Restart clusteru a spusteni vsech procesu dokonceny!      ${NC}"
echo -e "${BOLD}${GREEN}==================================================================${NC}"
echo -e "Grafana Dashboard: ${CYAN}http://192.168.0.233:3000/d/dds_status_01/5g-dds-testbed-status${NC}"
echo -e "Prometheus UI:     ${CYAN}http://192.168.20.14:9090${NC}"
echo -e "Evaluator Metrics: ${CYAN}http://192.168.20.12:9101/metrics${NC}"
echo ""
