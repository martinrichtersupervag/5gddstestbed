# FUNCTION – Decosis_CID

**Decosis_CID** (běží na `monitor-node`, CT `204`, `192.168.20.14`)

- **Soubory:** `decosis_cid_node.py`, `plevid_receiver.py`, `detector.py`, `ngva_stanag_dds.py`
- **Činnost:** Přijímá PLEVID/GVSP stream + KLV, přes abstraktní rozhraní `ObjectDetector` (připravené pro budoucí AI) publikuje STANAG 4676 detekce (`tank`, `autobus`, `clovek`), publikuje NGVA stav + QoS pro HUMS a hlídá `Decosis_gateway` (při ztrátě zdroje hlásí NGVA Alert `"no connection with Decosis video source"`).
- **Unit testy:** `test_decosis_cid.py` (2/2 OK).
