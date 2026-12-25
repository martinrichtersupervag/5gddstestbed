# AGENTS.md – Decosis_Registry

- Samostatný repozitář pro NGVA Registry Service (PCRS) dle AEP-4754 `Vehicle_Configuration_PSM`.
- V modulech s `IdlStruct` nikdy nepoužívat `from __future__ import annotations`.
- Každý `DataReader` musí mít `Qos(Policy.History.KeepLast(32))`, `take(N=64)` a filtrovat přes `isinstance(...)`.
- `resource_id = 0` je rezervováno (null asociace) a nesmí být nikdy přiděleno.
- V Prometheus `/metrics` (port `9107`) nikdy nepoužívat proměnlivé hodnoty jako labely.
