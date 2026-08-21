for ID in 201 202 203 204; do
  pct stop $ID 2>/dev/null || true
  pct destroy $ID --purge 2>/dev/null || true
done