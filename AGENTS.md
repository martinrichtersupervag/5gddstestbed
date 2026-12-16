# AGENTS.md – Decosis_ROS2

- **Role:** Zdroj videa a KLV metadat v externím segmentu (před `Decosis_gateway`), přenos přes simulovanou nebo reálnou 5G síť (TCP `5000`, `DSCP 46`).
- **Kontrakt:** Zachovej `DC5G` wire rámcování (`!4sIII` + binární KLV se 3 souřadnicemi + JPEG) i při budoucím přechodu na skutečnou kameru.
- **CycloneDDS:** Nepoužívej `from __future__ import annotations` u `IdlStruct`; filtruj `InvalidSample`; podporuj NGVA `BLOCK` / `UNBLOCK`.
- **Ověření:** Před commitem vždy spusť `python -m unittest discover -s tests -v` a aktualizuj `FUNCTION.MD` / `README.md`.
