# Decosis_HMI

Komponenta **Decosis_HMI** (Resource ID `1201`) je přímou součástí monorepa `5Gtestbed` (`5gddstestbed.git`). Poskytuje taktické webové rozhraní pro obsluhu vozidla na portu `8090` (`monitor-node`, `CT 204`, `192.168.20.14:8090`) v souladu s **NGVA 1.0 XCDR2 (`HMI_Presentation_1.0`, `Video_Tracking_1.0`)**.

## Funkce
- **Taktické webové HMI (`http://<proxmox-host>:8090`):**
  - Interaktivní **SVG taktická mapa APP-6(D) / STANAG 1241** detekovaných GPS/KLV poloh z `Decosis_CID` (`C_Position` + `C_Point_Of_Interest_Or_Feature`).
  - Počty a frekvence detekcí podle třídy (`tank`, `autobus`, `clovek`) i taktické identity (`HOSTILE`, `NEUTRAL`…), filtrování podle třídy a identity, zobrazení 20místného `SIDC` a omezená historie (`MAX_HISTORY = 100`).
  - Export detekcí ve standardním formátu **STANAG 4676 / AEDP-12 Ed. B V2 XML** (`GET /api/tracks/stanag4676.xml`).
  - **Přehledová tabulka kategorií** (náhled Top 5 přímo na `/` + kompletní seznam všech kategorií z katalogu na samostatné stránce `GET /categories`) s řazením shora podle **počtu** nebo **rychlosti nárůstu** (60s klouzavé okno, `/min` a `Hz`).
  - Stav spojení s `Decosis_CID` a odkaz na technický dohled `Decosis_HUMS` (`:8080`).
- **NGVA 1.0 XCDR2 komunikace:**
  - Odebírá `C_Video_Tracked_Object`, `C_Track_Data_VideoFrame`, `C_Position`, `C_Point_Of_Interest_Or_Feature`, `C_Actual_Resource` (včetně `dispose`), `C_Statistics` a `C_Actual_Video_Stream`.
  - Publikuje vlastní `C_Actual_Resource` (`1201`), `C_HMI_Application` a `C_Status_Information_Bar`.
- **HTTP / Prometheus API:** `GET /`, `GET /categories`, `GET /api/status`, `GET /api/categories?sort=count|rate`, `GET /api/tracks`, `GET /api/tracks/stanag4676.xml`, `POST /api/tracks/clear`, `GET /health`, `GET /metrics`.

## Spuštění a testy
```bash
CYCLONEDDS_URI=file:///etc/cyclonedds.xml python3 -u src/decosis_hmi_server.py --host 0.0.0.0 --port 8090
python -m unittest discover -s Decosis_HMI/tests -v
```

- [IDL/](./IDL/) – XCDR2 schémata (`LDM_Common`, `Vehicle_Configuration_PSM`, `HMI_Presentation_PSM`, `Video_PSM`, `VideoTracking_PSM`, `Navigation_Reference_PSM`, `Routes_PSM`). Vygenerované Python balíčky jsou v `src/P_*/` (+ `src/ngva_xcdr2_common.py`).
- [FUNCTION.MD](./FUNCTION.MD) | [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md)
