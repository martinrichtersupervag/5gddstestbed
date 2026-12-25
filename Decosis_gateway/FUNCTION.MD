# FUNCTION – Decosis_gateway

**Decosis_gateway** (běží na `dds-node`, CT `201`, `192.168.20.11`)

- **Soubory:** `decosis_gateway_node.py`, `plevid_gvsp.py`, `ngva_dds.py`
- **Činnost:** Přijímá 5G stream, přes Ethernet vysílá video + KLV ve formátu PLEVID / GigE Vision (GVSP) směrem na `Decosis_CID`.
- Jako NGVA DDS uzel publikuje stav pro HUMS, reaguje na QoS příkazy (`THROTTLE` / `RESUME`) a sleduje `Decosis_CID` (při výpadku CID zastaví video stream a hlásí NGVA Alert `"no connection Decosis CID"`).
- **Unit testy:** `test_decosis_gateway.py` (3/3 OK).
