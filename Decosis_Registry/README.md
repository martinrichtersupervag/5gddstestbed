# Decosis_Registry

Samostatný NGVA Registry Service (PCRS) démon (Resource ID `1001`) v monorepu `5Gtestbed` (`5gddstestbed.git`) podle AEP-4754 (`Vehicle_Configuration_1.0` a `Alarms_1.0`, **XCDR2** `@appendable`, `@nested`, `@key`).

- **Cílový uzel:** `registry-node` (`CT 205`, `192.168.20.15:9107`)
- **HTTP / Prometheus API:** `GET /status` (JSON souhrn), `GET /metrics` (`registry_registered_resources`, `registry_conflicts_total`, `registry_surplus_resources`, `registry_missing_resources`).
- **XCDR2 schémata:** [IDL/](./IDL/) (`LDM_Common.idl`, `Vehicle_Configuration_PSM.idl`, `Alarms_PSM.idl`) → `src/P_*/` + `src/ngva_xcdr2_common.py`.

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
python -m unittest discover -s Decosis_Registry/tests -v
```

- [FUNCTION.MD](./FUNCTION.MD) | [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md)
