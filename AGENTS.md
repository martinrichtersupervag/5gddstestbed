# AGENTS.md – Decosis_gateway

- **Role:** Hraniční uzel mezi 5G vstupem (`DC5G` TCP `5000`) a interní NGVA/PLEVID sběrnicí (`vmbr20`, PLEVID/GigE Vision GVSP UDP `5100`).
- **Povinné chování:**
  - Sleduj `Decosis_CID` přes NGVA: při výpadku nebo `BLOCKED` okamžitě zastav PLEVID stream a publikuj Alert `"no connection Decosis CID"`.
  - Podporuj QoS `THROTTLE` (včetně Caution alertu + 8s klouzavého okna pro FPS/průtok), `RESUME`, `BLOCK`, `UNBLOCK`.
- **CycloneDDS:** Nepoužívej `from __future__ import annotations` v `ngva_dds.py`; vždy `KeepLast(32)`, `take(N=64)` a filtrace `InvalidSample`.
- **Ověření:** Před commitem spusť `python -m unittest discover -s tests -v`.
