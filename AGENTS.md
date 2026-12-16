# AGENTS.md – Decosis_HUMS

- **Role:** Webový server (`:8080`) a NGVA monitorovací uzel zobrazující stav celého systému Decosis + Prometheus `/metrics`.
- **Povinné chování:**
  - Zobrazuj vlastní kartu `Decosis_HUMS` i karty všech uzlů s hintem z `FUNCTION.MD`, auto-jednotky (`MB/s` → `kB/s` → `B/s`), jedno přepínací QoS tlačítko, přepínací `Zablokovat`/`Odblokovat` tlačítka a historii 100 alertů (5 viditelných + scrollbar + pauza + doba od posledního alertu).
  - Na `/metrics` nikdy nedávej proměnlivý stav jako label na gauge metrice.
- **CycloneDDS:** Nepoužívej `from __future__ import annotations` v `ngva_hums_dds.py`; vždy `KeepLast(32)`, `take(N=64)` a filtrace `InvalidSample`.
- **Ověření:** Před commitem spusť `python -m unittest discover -s tests -v`.
