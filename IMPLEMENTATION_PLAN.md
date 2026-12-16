# IMPLEMENTATION_PLAN – Decosis_HMI

## Cíl
Poskytnout obsluze vozidla samostatný uzel s taktickým webovým HMI rozhraním pro vizualizaci výstupů z `Decosis_CID` (`STANAG4676/Decosis/TrackReport`) bez zásahu do stávajících datových toků videa.

## Komponenty
1. `src/ngva_hmi_dds.py` – CycloneDDS participant (`KeepLast(32)`, `take(N=64)`, filtrace `InvalidSample`) pro odběr `STANAG4676/Decosis/TrackReport` a `NGVA/Decosis/NodeStatus` a publikaci vlastního 1 Hz `NGVA/Decosis/NodeStatus`.
2. `src/hmi_state_store.py` – Thread-safe in-memory úložiště detekcí, statistik podle tříd, GPS souřadnic a stavu zdroje `Decosis_CID`.
3. `src/decosis_hmi_server.py` – `ThreadingHTTPServer` (`:8090`) poskytující taktické HTML5/SVG HMI, REST JSON API (`/api/status`, `/api/tracks`, `/health`) a Prometheus `/metrics`.
4. `tests/test_decosis_hmi.py` – Unit testy state store, DDS mock sběrnice a HTTP API/metrics endpointů.
