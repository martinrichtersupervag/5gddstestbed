# FUNCTION – Decosis_HMI

**Decosis_HMI** (běží na `monitor-node`, CT `204`, `192.168.20.14:8090`, Resource ID `1201`)

- **Soubory:** `decosis_hmi_server.py`, `hmi_state_store.py`, `ngva_hmi_dds.py`
- **Činnost:** Taktické webové HMI rozhraní pro obsluhu vozidla dle `HMI_Presentation_1.0` (`P_HMI_Presentation_PSM`, XCDR2). Odebírá `C_Video_Tracked_Object`, `C_Track_Data_VideoFrame` a `C_Position` z `Decosis_CID`, zobrazuje klasifikované cíle (`tank`, `autobus`, `clovek`), spolehlivost a WGS84 KLV souřadnice na taktické mapě a publikuje `C_Actual_Resource`, `C_HMI_Application` a `C_Status_Information_Bar`.
- **Unit testy:** `test_decosis_hmi.py`.
