# AGENTS.md – Decosis_HMI

- **Role:** Taktické webové HMI (`:8090`) pro obsluhu vozidla (součást monorepa `5Gtestbed`, Resource ID `1201`) zobrazující detekce ze systému `Decosis_CID` a publikující vlastní 1 Hz NGVA heartbeat.
- **Povinné chování:**
  - Odebírat čistá NGVA 1.0 XCDR2 témata z `Decosis_CID` (`Video_Tracking_1.0`, `Tactical_Sensor_1.0`, `Navigation_Reference_1.0`, `HMI_Presentation_1.0`) a zobrazovat třídu objektu, spolehlivost, GPS souřadnice z KLV a historii detekcí v taktickém přehledu (interaktivní SVG GPS mapa + tabulka).
  - Publikovat 1 Hz NGVA heartbeat (`resource_id=1201`), aby byl uzel viditelný v `Decosis_HUMS`, `Decosis_Registry` a Grafaně.
  - Na `/metrics` nikdy nedávej proměnlivý stav jako label na gauge metrice.
- **CycloneDDS:** Nepoužívej `from __future__ import annotations` v `ngva_hmi_dds.py` ani v generovaných `src/P_*`; vždy `KeepLast(32)`, `take(N=64)` a filtrace `InvalidSample`.
- **Ověření:** Před commitem spusť `python -m unittest discover -s tests -v`.
