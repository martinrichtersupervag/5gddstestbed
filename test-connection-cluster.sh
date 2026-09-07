#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -f "inventory.ini" ]; then
  echo "[!] Soubor inventory.ini v $SCRIPT_DIR nebyl nalezen!"
  exit 1
fi

# Aktivace SSH Agenta pokud nebezi
if [ -z "$SSH_AUTH_SOCK" ]; then
  eval "$(ssh-agent -s)"
  ssh-add /root/.ssh/id_ed25519 2>/dev/null || true
fi

echo "=================================================="
echo "[+] Testuji konektivitu Ansible na vsechny uzly..."
echo "=================================================="

ansible all -i inventory.ini -m ping "$@"
