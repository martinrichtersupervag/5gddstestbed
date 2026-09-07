#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 1. Kontrola existence inventare a playbooku
if [ ! -f "inventory.ini" ] || [ ! -f "site.yml" ]; then
  echo "[!] Chybi inventory.ini nebo site.yml v $SCRIPT_DIR"
  exit 1
fi

# 2. Nastaveni SSH Agenta pokud nebezi
if [ -z "$SSH_AUTH_SOCK" ]; then
  eval "$(ssh-agent -s)"
  ssh-add /root/.ssh/id_ed25519 2>/dev/null || true
fi

echo "=================================================="
echo "[+] Spoustim aktualizaci clusteru pres Ansible..."
echo "=================================================="

# 3. Spusteni playbooku (s predanim pripadnych parametru jako napr. --start-at-task)
ansible-playbook -i inventory.ini site.yml "$@"

echo "=================================================="
echo "[+] Aktualizace clusteru byla uspesne dokoncena."
echo "=================================================="
