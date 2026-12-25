# Decosis_HMI

Taktický vizualizační uzel pro obsluhu vozidla v architektuře **NGVA / STANAG 4676**.

## Funkce
- Odebírá DDS téma `STANAG4676/Decosis/TrackReport` publikované uzlem `Decosis_CID`.
- Sleduje stav zdroje `Decosis_CID` přes `NGVA/Decosis/NodeStatus`.
- Publikuje vlastní 1 Hz heartbeat `NGVA/Decosis/NodeStatus` (`node_id="Decosis_HMI"`), aby byl viditelný v `Decosis_HUMS`.
- Vystavuje taktické webové HMI na portu `8090` (SVG GPS taktický přehled + tabulka detekcí + filtrování podle třídy).
- Exportuje Prometheus metriky na `/metrics`.

## Spuštění
```bash
CYCLONEDDS_URI=file:///etc/cyclonedds.xml python3 -u src/decosis_hmi_server.py --host 0.0.0.0 --port 8090
```

## Unit testy
```bash
python3 -m unittest discover -s tests -v
```
