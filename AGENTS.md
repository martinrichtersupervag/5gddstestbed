# AGENTS.md – Decosis_CID

- **Role:** Příjemce PLEVID/GVSP videa (UDP `5100`), NGVA uzel (stav pro HUMS + hlídání `Decosis_gateway`) a publisher detekcí dle STANAG 4676.
- **Povinné chování:**
  - Pokud `Decosis_gateway` nemá spojení s `Decosis_ROS2`, publikuj NGVA Alert `"no connection with Decosis video source"`.
  - Zachovej 8s klouzavé okno pro FPS/průtok a podporu `BLOCK` / `UNBLOCK`.
  - Budoucí LLM/AI modely implementuj výhradně jako podtřídu `ObjectDetector` (neblokující NGVA 1 Hz heartbeat!).
- **CycloneDDS:** Nepoužívej `from __future__ import annotations` v `ngva_stanag_dds.py`; vždy `KeepLast(32)`, `take(N=64)` a filtrace `InvalidSample`.
- **Ověření:** Před commitem spusť `python -m unittest discover -s tests -v`.
