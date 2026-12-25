# Decosis_Registry

Samostatný NGVA Registry Service (PCRS) démon pro testbed `5Gtestbed` / `Decosis` podle AEP-4754 (`Vehicle_Configuration_PSM`).

## Spuštění
```bash
python3 src/decosis_registry_node.py \
  --db /var/lib/decosis_registry/registry.db \
  --config config/vehicle_configuration.json \
  --port 9107 \
  --domain 0
```

## Uvolnění dříve resetovaného ID
```bash
python3 src/decosis_registry_node.py --db /var/lib/decosis_registry/registry.db --release-id 2101
```

## Testy
```bash
python -m unittest discover -s tests -v
```
