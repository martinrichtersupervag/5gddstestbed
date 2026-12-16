# FUNCTION – Decosis_HMI

**Decosis_HMI** (běží na `monitor-node`, CT `204`, `192.168.20.14:8090`)

- **Soubory:** `decosis_hmi_server.py`, `hmi_state_store.py`, `ngva_hmi_dds.py`
- **Činnost:** Taktické webové HMI rozhraní pro obsluhu vozidla. Odebírá DDS `STANAG4676/Decosis/TrackReport` z `Decosis_CID`, zobrazuje klasifikované cíle (`tank`, `autobus`, `clovek`), spolehlivost, GPS souřadnice z KLV na taktické mapě a v historii detekcí, a publikuje vlastní 1 Hz NGVA `NodeStatus` heartbeat pro `Decosis_HUMS`.
- **Unit testy:** `test_decosis_hmi.py`.
