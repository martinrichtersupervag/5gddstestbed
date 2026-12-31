# Decosis_HUMS

Komponenta **Decosis_HUMS** (Health and Usage Monitoring System, Resource ID `1101`) je přímou součástí monorepa `5Gtestbed` (`5gddstestbed.git`). Běží na `monitor-node` (`CT 204`, `192.168.20.14:8080`) jako webový server, Prometheus exporter (`/metrics`) a monitorovací uzel nad čistými **NGVA 1.0 XCDR2** topicy.

## Role v architektuře

```text
[Decosis_Registry / gateway / CID / HMI] ──(NGVA 1.0 XCDR2 DDS)──▶ [Decosis_HUMS (ID 1101)] ──▶ Web UI (:8080) & /metrics
```

### Klíčové funkce
1. **NGVA 1.0 XCDR2 odběr a korelace:**
   - Odebírá `C_Actual_Resource` (včetně okamžité detekce XCDR2 `dispose`), `C_Registry_Service`, `C_Actual_Video_Stream`, `C_Statistics`, `C_Status_Information_Bar`, `C_Alarm_Condition_Specification` + `C_Actual_Alarm`, `C_Track_Data_VideoFrame`, `C_Video_Tracked_Object`, `C_Position` a `C_Point_Of_Interest_Or_Feature` (klasifikace AEDP-12: APP-6(D) + STANAG 1241).
   - Publikuje vlastní `C_Actual_Resource`, `C_Alarm_Category_Specification` a řídicí příkazy `P_Video_PSM::{C_Actual_Video_Stream_setFrameRate, cancelVideoStream, requestVideoStream}`.
2. **Webová stavová stránka (`http://<proxmox-host>:8080`):**
   - **Přehled přenosu videa:** automatické jednotky (`MB/s` → `kB/s` → `B/s`), počet přijatých snímků, stabilní FPS (8s okno) a stav QoS (`PLNÝ` / `OMEZENO`).
   - **Karty zdraví uzlů:** stav všech uzlů včetně `Decosis_HUMS` a `Decosis_Registry` s nápovědou načítanou z `FUNCTION.MD`.
   - **Ovládací prvky:** přepínací QoS tlačítko (`0.25 Hz` ↔ plný přenos) a `Zablokovat` / `Odblokovat` pro `Decosis_ROS2` (proxy `3001`), `Decosis_gateway` (`2001`) a `Decosis_CID` (`2101`).
   - **Panel NGVA Alerty:** historie až 100 záznamů (včetně `[VYČIŠTĚNO]`), doba od posledního alertu a pozastavení/obnovení výpisu.
   - **Tabulka posledních detekcí** z `Decosis_CID`.
3. **API & Prometheus:** `GET /api/status`, `GET /metrics`, `POST /api/qos/{throttle,resume}`, `POST /api/node/{node}/{block,unblock}`.

## Podklady a testy

- [IDL/](./IDL/) – XCDR2 schémata (`LDM_Common`, `Vehicle_Configuration_PSM`, `Alarms_PSM`, `Video_PSM`, `VideoTracking_PSM`, `Tactical_Sensor_PSM`, `Navigation_Reference_PSM`, `Routes_PSM`, `HMI_Presentation_PSM`). Vygenerované Python balíčky jsou v `src/P_*/` (+ `src/ngva_xcdr2_common.py`).
- [FUNCTION.MD](./FUNCTION.MD) | [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md)
- **Unit testy:** `python -m unittest discover -s Decosis_HUMS/tests -v`
