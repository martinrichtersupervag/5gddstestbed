# AGENTS.md – Decosis_Registry

- Součást monorepa `5Gtestbed` – NGVA Registry Service (PCRS, Resource ID `1001`) dle AEP-4754 `Vehicle_Configuration_PSM` (XCDR2 `IDL/` + `src/P_*/`).
- V modulech s `IdlStruct` nikdy nepoužívat `from __future__ import annotations`.
- Každý `DataReader` musí mít `Qos(Policy.History.KeepLast(32))`, `take(N=64)` a filtrovat přes `isinstance(...)`.
- `resource_id = 0` je rezervováno (null asociace) a nesmí být nikdy přiděleno.
- V Prometheus `/metrics` (port `9107`) nikdy nepoužívat proměnlivé hodnoty jako labely.
