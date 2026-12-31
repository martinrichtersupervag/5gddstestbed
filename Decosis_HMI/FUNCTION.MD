# FUNCTION – Decosis_HMI

**Decosis_HMI** (běží na `monitor-node`, CT `204`, `192.168.20.14:8090`, Resource ID `1201`)

- **Soubory:** `decosis_hmi_server.py`, `hmi_state_store.py`, `ngva_hmi_dds.py`
- **Činnost:** Taktické webové HMI rozhraní pro obsluhu vozidla dle `HMI_Presentation_1.0`, `Video_Tracking_1.0` a `Routes_1.0` (XCDR2). Odebírá `C_Video_Tracked_Object`, `C_Track_Data_VideoFrame`, `C_Position` a `C_Point_Of_Interest_Or_Feature` z `Decosis_CID`, zobrazuje cíle klasifikované podle **STANAG 4676 / AEDP-12** (`ObjectClass` dle APP-6(D), 20místný `SIDC` a taktickou identitu `ID1241` dle STANAG 1241), přehledovou tabulku kategorií (Top 5 na `/` a všechny na `/categories`, řazení podle počtu nebo rychlosti nárůstu přes `/api/categories`), exportuje `GET /api/tracks/stanag4676.xml` a publikuje `C_Actual_Resource`, `C_HMI_Application` a `C_Status_Information_Bar`.
- **Unit testy:** `test_decosis_hmi.py`.
