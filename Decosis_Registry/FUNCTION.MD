# FUNCTION – Decosis_Registry

**Decosis_Registry** (běží jako samostatný démon na `registry-node`, CT `205`, `192.168.20.15`, Resource ID `1001`)

- **Soubory:** `decosis_registry_node.py`, `registry_store.py`, `ngva_vehicle_config_dds.py`, `ngva_registry_client.py`
- **Činnost:** Implementuje NGVA Registry Service (PCRS) podle AEP-4754 Vol III (`NGVA_INF_094`), Vol V (`NGVA_DM_030/031/033`) a XCDR2 modulů `Vehicle_Configuration_1.0` (`P_Vehicle_Configuration_PSM`) a `Alarms_1.0` (`P_Alarms_PSM`).
  - Přiděluje unikátní perzistentní 4místná Resource ID (`1000–1999` infrastruktura, `2000–2999` zpracování/brány, `3000–3999` externí zdroje přes proxy, `9000–9999` surplus; `0` je trvale rezervováno jako null).
  - Udržuje perzistentní mapování UUID ↔ Resource ID/Descriptor v SQLite (`/var/lib/decosis_registry/registry.db`).
  - Zpracovává `C_Registry_Service_requestResourceId`, `C_Registry_Service_resourceIdMapping`, `C_Actual_Resource_supplyResourceId`, `C_Actual_Resource_resetStaticResource` a `C_Actual_Configured_Vehicle_reportIdConflict`.
  - Publikuje `C_Registry_Service`, `C_Actual_Resource` a `C_Actual_Alarm` (XCDR2 `@appendable`, `@key`) a `/metrics` (port `9107`) pro Prometheus.
- **Unit testy:** `test_decosis_registry.py`.
