---
description: Kontrakty interního segmentu za gateway (Decosis_gateway, PLEVID/GigE Vision, NGVA DDS, Decosis_CID s AI/LLM, Decosis_HUMS).
---

# Interní segment – za `Decosis_gateway` (NGVA + PLEVID + STANAG 4676)

## Datové a protokolové kontrakty
1. **PLEVID / GigE Vision (GVSP po Ethernetu, UDP `5100`):**
   - `Decosis_gateway` balí příchozí JPEG + KLV do standardních GVSP paketů: Data Leader (`0x01`) → Data Payload (`0x03`, max 1200 B) → Data Trailer (`0x02` s KLV chunkem).
   - Každý nový video odběratel za bránou musí přijímat tento GVSP formát (v souladu s `Provázání PLEVID a NGVA v ČOS.pdf`).
2. **NGVA DDS témata (zarovnaná s `IDL_FILES`):**
   - `NGVA/Decosis/NodeStatus` (`P_LDM_Common.DecosisNodeStatus`) – periodický 1 Hz heartbeat všech uzlů.
   - `NGVA/Decosis/Alarm` (`P_Alarms_PSM.DecosisAlarm`) – stavy `Unacknowledged` / `Cleared`, kategorie `Warning` / `Caution`.
   - `NGVA/Decosis/QoSCommand` (`P_Video_PSM.DecosisQoSCommand`) – příkazy `THROTTLE`, `RESUME`, `BLOCK`, `UNBLOCK`.
   - `STANAG4676/Decosis/TrackReport` (`STANAG_4676.TrackReport`) – publikace detekovaných objektů + KLV souřadnic.
   - `P_Vehicle_Configuration_PSM__C_*` (`P_Vehicle_Configuration_PSM::C_*`, generováno z oficiálního IDL přes `idlc -l py`) – NGVA Registry Service (PCRS): `C_Actual_Resource`, `C_Registry_Service`, `C_Registry_Service_requestResourceId`, `C_Registry_Service_resourceIdMapping`, `C_Actual_Resource_supplyResourceId`, `C_Actual_Resource_resetStaticResource`, `C_Actual_Configured_Vehicle_reportIdConflict`.
     - `Decosis_Registry` běží jako samostatný démon na `registry-node` (CT `205`, `192.168.20.15`, `/metrics` na portu `9107`).
     - 4místné rozsahy: `1000–1999` infrastruktura (Registry `1001`), `2000–2999` zpracování/brány, `3000–3999` externí zdroje přes proxy (`Decosis_ROS2` registruje `Decosis_gateway`), `9000–9999` surplus; `0` je trvale rezervováno jako null.

## Povinné provozní chování (nesmí se rozbít)
- **Vzájemné hlídání a alerty:**
  - `Decosis_gateway` sleduje `Decosis_CID`: při výpadku nebo `status=BLOCKED` okamžitě (`last_cid_ts = 0.0`) zastaví publikaci PLEVID streamu a hlásí `"no connection Decosis CID"`.
  - `Decosis_CID` sleduje `Decosis_gateway`: pokud brána nemá zdroj `Decosis_ROS2`, hlásí `"no connection with Decosis video source"`.
- **QoS throttling:**
  - Při `THROTTLE` brána omezí průtok (např. `0.25 Hz`) a publikuje Caution alert `QoS traffic throttling active (0.25 Hz)`.
  - Výpočet FPS a průtoku v `Decosis_gateway` i `Decosis_CID` musí používat **8s klouzavé okno (`deque`)** (zabraňuje blikání `0–1 Hz` při nízkém FPS).
- **Abstrakce detektoru v `Decosis_CID` (příprava na LLM/AI):**
  - Veškerá detekce objektů jde přes `ObjectDetector.detect(jpeg_bytes, klv)`.
  - Budoucí napojení **LLM / VLM / AI modelu** se provádí výhradně implementací nové podtřídy `ObjectDetector` (asynchronní nebo s timeoutem, aby neblokovala NGVA heartbeat vlákno!).
- **`Decosis_HUMS`:**
  - Zobrazuje vlastní stav `Decosis_HUMS` + všechny uzly s hintem z `FUNCTION.MD`, automatické jednotky (`MB/s` → `kB/s` → `B/s`), jedno přepínací QoS tlačítko, přepínací `Zablokovat`/`Odblokovat` tlačítka, historii 100 alertů (5 viditelných + scrollbar + pauza + doba od posledního alertu) a `/metrics` pro Prometheus.
