# FUNCTION – Decosis_gateway

**Decosis_gateway** (běží na `dds-node`, CT `201`, `192.168.20.11`, Resource ID `2001` + proxy `3001`)

- **Soubory:** `decosis_gateway_node.py`, `plevid_gvsp.py`, `ngva_dds.py`
- **Činnost:** Přijímá externí 5G stream (`DC5G` TCP `5000`), zastupuje externí zdroj `Decosis_ROS2` v NGVA doméně jako proxy Resource ID `3001` (`C_Actual_Resource`, `C_Actual_Video_Source`) a přes Ethernet vysílá video + KLV ve formátu PLEVID / GigE Vision (GVSP UDP `5100`) směrem na `Decosis_CID`.
- **NGVA 1.0 XCDR2 (`Video_1.0`, `Vehicle_Configuration_1.0`, `Alarms_1.0`):** Publikuje `C_Actual_Resource`, `C_Actual_Video_Stream`, `C_Statistics`, `C_Alarm_Condition_Specification` a `C_Actual_Alarm`; reaguje na `C_Actual_Video_Stream_setFrameRate` (QoS `0.25 Hz` / `1.0 Hz`), `cancelVideoStream` / `requestVideoStream` (`2001` i proxy `3001`) a sleduje `Decosis_CID` (`2101`, včetně XCDR2 `dispose`).
- **Unit testy:** `test_decosis_gateway.py`.
