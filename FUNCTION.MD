# FUNCTION – Decosis_HUMS

**Decosis_HUMS** (běží na `monitor-node`, CT `204`, `192.168.20.14:8080`)

- **Soubory:** `decosis_hums_server.py`, `state_store.py`, `ngva_hums_dds.py`
- **Činnost:** Webový server se živou stavovou stránkou (přenos v MB/s, kB/s, B/s, počet přijatých obrázků, FPS, stav uzlů včetně vlastního stavu HUMS, NGVA alerty, STANAG 4676 detekce a tlačítka pro QoS omezení/uvolnění a blokování uzlů).
- **Unit testy:** `test_decosis_hums.py` (1/1 OK).
