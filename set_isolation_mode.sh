#!/bin/bash
# Prepinani rezimu izolace DDS sbernice na Proxmox hostiteli:
#   ./set_isolation_mode.sh strict       (vychozi - plna izolace, zadny odchozi internet)
#   ./set_isolation_mode.sh maintenance  (docasne povoli HTTP/HTTPS/DNS pro apt/git)
set -e

MODE="${1:-strict}"
BRIDGE="${2:-${DDS_BRIDGE:-vmbr20}}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -x /usr/local/sbin/dds_isolation_firewall.sh ]; then
  /usr/local/sbin/dds_isolation_firewall.sh "$MODE" "$BRIDGE"
else
  bash "$SCRIPT_DIR/files/dds_isolation_firewall.sh" "$MODE" "$BRIDGE"
fi
