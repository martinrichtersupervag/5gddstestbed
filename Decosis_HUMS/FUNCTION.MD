# FUNCTION – Decosis_HUMS

**Decosis_HUMS** (běží na `monitor-node`, CT `204`, `192.168.20.14:8080`, Resource ID `1101`)

- **Soubory:** `decosis_hums_server.py`, `state_store.py`, `ngva_hums_dds.py`
- **Činnost:** Webový server a Prometheus `/metrics` exporter nad čistými NGVA 1.0 XCDR2 topicy (`Alarms_1.0`, `Vehicle_Configuration_1.0`, `Video_1.0`, `Video_Tracking_1.0`, `Routes_1.0`). Odebírá `C_Actual_Resource` (včetně XCDR2 `dispose`), `C_Statistics`, `C_Actual_Video_Stream`, `C_Alarm_Condition_Specification` + `C_Actual_Alarm`, `C_Video_Tracked_Object` + `C_Position` + `C_Point_Of_Interest_Or_Feature` (klasifikace **STANAG 4676 / AEDP-12**: APP-6(D) kód, `SIDC`, `ID1241`) a ovládá tok videa přes `C_Actual_Video_Stream_setFrameRate`, `cancelVideoStream` a `requestVideoStream`.
- **Unit testy:** `test_decosis_hums.py`.
