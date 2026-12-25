# AGENTS.md – Decosis_HMI

- **Role:** Taktické webové HMI (`:8090`) pro obsluhu vozidla zobrazující detekce ze systému `Decosis_CID` (`STANAG4676/Decosis/TrackReport`) a publikující vlastní 1 Hz NGVA `NodeStatus` heartbeat.
- **Povinné chování:**
  - Odebírat DDS téma `STANAG4676/Decosis/TrackReport` a zobrazovat třídu objektu, spolehlivost, GPS souřadnice z KLV a historii detekcí v taktickém přehledu (radar/mapa + tabulka).
  - Publikovat 1 Hz `NGVA/Decosis/NodeStatus` (`node_id="Decosis_HMI"`), aby byl uzel viditelný v `Decosis_HUMS` a Grafaně.
  - Na `/metrics` nikdy nedávej proměnlivý stav jako label na gauge metrice.
- **CycloneDDS:** Nepoužívej `from __future__ import annotations` v `ngva_hmi_dds.py`; vždy `KeepLast(32)`, `take(N=64)` a filtrace `InvalidSample`.
- **Ověření:** Před commitem spusť `python -m unittest discover -s tests -v`.
