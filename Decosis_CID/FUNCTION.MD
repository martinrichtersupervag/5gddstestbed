# FUNCTION – Decosis_CID

**Decosis_CID** (běží na `monitor-node`, CT `204`, `192.168.20.14`, Resource ID `2101`)

- **Soubory:** `decosis_cid_node.py`, `plevid_receiver.py`, `detector.py`, `ngva_stanag_dds.py`
- **Činnost:** Přijímá PLEVID/GVSP stream + KLV (UDP `5100`), přes abstraktní rozhraní `ObjectDetector` klasifikuje cíle podle **STANAG 4676 / AEDP-12 Ed. B V2** (`ObjectClass` dle **APP-6(D)** + `ID1241` dle **STANAG 1241** + 20místný `SIDC`: `tank` = `15:120200 HOSTILE`, `autobus` = `15:160303 NEUTRAL`, `clovek` = `27:110000 NEUTRAL`) a publikuje čisté NGVA 1.0 XCDR2 topicy z modulů `Video_Tracking_1.0` (`C_Video_Tracker`, `C_Video_Tracked_Object`, `C_Track_Data_VideoFrame`), `Tactical_Sensor_1.0` (`C_Detection`, `C_Detection_Location`), `Navigation_Reference_1.0` (`C_Position` v WGS84 radiánech a metrech) a `Routes_1.0` (`C_Point_Of_Interest_Or_Feature`).
- Publikuje `C_Actual_Resource`, `C_Actual_Video_Sink`, `C_Statistics` a hlídá `Decosis_gateway` (`C_Actual_Alarm` `"no connection with Decosis video source"`).
- **Unit testy:** `test_decosis_cid.py`.
