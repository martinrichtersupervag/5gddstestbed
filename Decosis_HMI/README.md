# Decosis_HMI

Komponenta **Decosis_HMI** (Resource ID `1201`) je přímou součástí monorepa `5Gtestbed` (`5gddstestbed.git`). Poskytuje taktické webové rozhraní pro obsluhu vozidla na portu `8090` (`monitor-node`, `CT 204`, `192.168.20.14:8090`) v souladu s **NGVA 1.0 XCDR2 (`HMI_Presentation_1.0`, `Video_Tracking_1.0`)**.

## Funkce
- **Taktické webové HMI (`http://<proxmox-host>:8090`):**
  - Interaktivní **SVG taktická mapa detekovaných GPS/KLV poloh** z `Decosis_CID` (`P_Navigation_Reference_PSM::C_Position`).
  - Počty a frekvence detekcí podle třídy (`tank`, `autobus`, `clovek`), filtrování podle třídy a omezená historie (posledních 100 detekcí).
  - Stav spojení s `Decosis_CID` a odkaz na technický dohled `Decosis_HUMS` (`:8080`).
- **NGVA 1.0 XCDR2 komunikace:**
  - Odebírá `C_Video_Tracked_Object`, `C_Track_Data_VideoFrame`, `C_Position`, `C_Actual_Resource` (včetně `dispose`), `C_Statistics` a `C_Actual_Video_Stream`.
  - Publikuje vlastní `C_Actual_Resource` (`1201`), `C_HMI_Application` a `C_Status_Information_Bar`.
- **HTTP / Prometheus API:** `GET /`, `GET /api/status`, `GET /api/tracks`, `POST /api/tracks/clear`, `GET /health`, `GET /metrics`.

## Spuštění a testy
```bash
CYCLONEDDS_URI=file:///etc/cyclonedds.xml python3 -u src/decosis_hmi_server.py --host 0.0.0.0 --port 8090
python -m unittest discover -s Decosis_HMI/tests -v
```

- [IDL/](./IDL/) – XCDR2 schémata (`LDM_Common`, `Vehicle_Configuration_PSM`, `HMI_Presentation_PSM`, `Video_PSM`, `VideoTracking_PSM`, `Navigation_Reference_PSM`). Vygenerované Python balíčky jsou v `src/P_*/` (+ `src/ngva_xcdr2_common.py`).
- [FUNCTION.MD](./FUNCTION.MD) | [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md)
