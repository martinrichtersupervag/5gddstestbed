#!/bin/bash
# ==============================================================================
# Helper pro dynamicke nacitani konfigurace z Ansible inventory.ini
# ==============================================================================

INVENTORY_FILE="${1:-${INVENTORY_FILE:-inventory.ini}}"

if [ ! -f "$INVENTORY_FILE" ]; then
  # Zkusime relativne k adresari skriptu
  if [ -f "$(dirname "${BASH_SOURCE[0]}")/../$INVENTORY_FILE" ]; then
    INVENTORY_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/$INVENTORY_FILE"
  elif [ -f "$(dirname "${BASH_SOURCE[0]}")/$INVENTORY_FILE" ]; then
    INVENTORY_FILE="$(dirname "${BASH_SOURCE[0]}")/$INVENTORY_FILE"
  else
    echo -e "\033[0;31m[!] Soubor inventare '$INVENTORY_FILE' nebyl nalezen!\033[0m" >&2
    return 1 2>/dev/null || exit 1
  fi
fi

# Nacteni pct kontejneru pro autodetekci CT_ID podle jmena
declare -A PCT_MAP=()
if command -v pct &>/dev/null; then
  while read -r vmid ctname; do
    if [[ "$vmid" =~ ^[0-9]+$ ]] && [ -n "$ctname" ]; then
      PCT_MAP["$ctname"]="$vmid"
    fi
  done < <(pct list 2>/dev/null | awk 'NR>1 {print $1, $NF}')
fi

# Inicializace promennych roli
DDS_HOST=""
DDS_IP=""
DDS_CT_ID=""

ROS2_HOST=""
ROS2_IP=""
ROS2_CT_ID=""

GW_HOST=""
GW_IP=""
GW_CT_ID=""

MON_HOST=""
MON_IP=""
MON_CT_ID=""

ALL_NODES=()

# Parsovani inventory.ini radek po radku
CURRENT_GROUP=""
while IFS= read -r line || [ -n "$line" ]; do
  # Odstraneni mezer na zacatku a konci
  line="$(echo "$line" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  
  # Preskocit prazdne radky a komentare
  [[ -z "$line" || "$line" =~ ^[#\;] ]] && continue

  # Detekce sekce / skupiny napr. [dds_nodes]
  if [[ "$line" =~ ^\[(.*)\]$ ]]; then
    CURRENT_GROUP="${BASH_REMATCH[1]}"
    continue
  fi

  # Preskocit sekce s promennymi jako [all:vars]
  [[ "$CURRENT_GROUP" =~ :vars$ ]] && continue

  # Extrakce nazvu hosta a parametru
  read -r host_name rest <<< "$line"
  [ -z "$host_name" ] && continue

  ip=""
  ct_id=""
  for token in $rest; do
    case "$token" in
      ansible_host=*)
        ip="${token#ansible_host=}"
        ;;
      node_ip=*)
        [ -z "$ip" ] && ip="${token#node_ip=}"
        ;;
      ct_id=*|vmid=*)
        ct_id="${token#*=}"
        ;;
    esac
  done

  # Pokud ct_id neni v inventory.ini, zkusime autodetekci z Proxmoxu podle hostname
  if [ -z "$ct_id" ] && [ -n "${PCT_MAP[$host_name]}" ]; then
    ct_id="${PCT_MAP[$host_name]}"
  fi

  # Prirazeni do specifickych roli podle nazvu skupiny
  case "$CURRENT_GROUP" in
    dds_nodes|dds)
      DDS_HOST="$host_name"; DDS_IP="$ip"; DDS_CT_ID="$ct_id"
      desc="DDS Base Station"
      ;;
    ros2_nodes|ros2)
      ROS2_HOST="$host_name"; ROS2_IP="$ip"; ROS2_CT_ID="$ct_id"
      desc="ROS2 / Gazebo Evaluator"
      ;;
    gateway_nodes|gateway)
      GW_HOST="$host_name"; GW_IP="$ip"; GW_CT_ID="$ct_id"
      desc="5G Core & RAN Gateway"
      ;;
    monitoring_nodes|monitoring)
      MON_HOST="$host_name"; MON_IP="$ip"; MON_CT_ID="$ct_id"
      desc="Prometheus & Grafana"
      ;;
    *)
      desc="$CURRENT_GROUP"
      ;;
  esac

  ALL_NODES+=("${ct_id}:${host_name}:${ip}:${CURRENT_GROUP}:${desc}")
done < "$INVENTORY_FILE"

# Aktivace SSH Agenta pokud existuje klic
if [ -f "/root/.ssh/id_ed25519" ]; then
  if [ -z "$SSH_AUTH_SOCK" ]; then
    eval "$(ssh-agent -s)" >/dev/null 2>&1 || true
    ssh-add /root/.ssh/id_ed25519 >/dev/null 2>&1 || true
  fi
fi

# Funkce pro spusteni prikazu na uzlu (preferuje pct exec, zaloha SSH)
run_on_node() {
  local id="$1"
  local ip="$2"
  local cmd="$3"

  if [ -n "$id" ] && command -v pct &>/dev/null && pct status "$id" &>/dev/null; then
    pct exec "$id" -- bash -c "$cmd"
  elif [ -n "$ip" ]; then
    ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 -o BatchMode=yes root@"$ip" "$cmd"
  else
    echo -e "\033[0;31m[!] Nelze spustit prikaz - chybi CT ID i IP adresa!\033[0m" >&2
    return 1
  fi
}
