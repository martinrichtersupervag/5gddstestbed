#!/bin/bash
# Podpora dynamickych slotu (SLOT_ID=0..8, vychozi 0 -> CT 201-204)
SLOT_ID="${SLOT_ID:-0}"
if [ "$1" = "--slot" ] && [ -n "$2" ]; then
  SLOT_ID="$2"
fi

CT_BASE=$((200 + SLOT_ID * 10))
CT_IDS="${CT_IDS:-$((CT_BASE + 1)) $((CT_BASE + 2)) $((CT_BASE + 3)) $((CT_BASE + 4))}"

for ID in $CT_IDS; do
  pct stop "$ID" 2>/dev/null || true
  pct destroy "$ID" --purge 2>/dev/null || true
done
