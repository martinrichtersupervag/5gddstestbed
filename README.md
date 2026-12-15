# Decosis_HUMS

Komponenta **Decosis_HUMS** (Health and Usage Monitoring System) je webový server a NGVA monitorovací uzel, který v reálném čase vyhodnocuje a zobrazuje provozní stav celého řetězce **Decosis** (`Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID`).

> Tento adresář je koncipován jako **samostatný podřízený repozitář** s vlastním životním cyklem (nezávislý na infrastrukturním repozitáři `5Gtestbed`).

## Role v architektuře

```text
[Decosis_ROS2] ──(5G)──▶ [Decosis_gateway] ──(PLEVID / Ethernet)──▶ [Decosis_CID]
                                 │                                         │
                                 └──────────(NGVA DDS: stav, QoS, Alerty)──┴──▶ [Decosis_HUMS]
                                                                                     │
                                                                                     ▼
                                                                             [Web UI / HTTP]
```

### Klíčové funkce
1. **NGVA DDS Subscriber (stav, QoS, Alerty):**
   - Odebírá stavové zprávy z uzlů `Decosis_gateway` a `Decosis_CID` (a volitelně i `Decosis_ROS2` / `monitor-node`).
   - Sleduje aktivní NGVA Alerty (`Alarms_1.0`), zejména:
     - `"no connection with Decosis video source"` (hlášený z `Decosis_CID`),
     - `"no connection Decosis CID"` (hlášený z `Decosis_gateway`).
2. **Webový server se stavovou stránkou systému Decosis:**
   - **Přehled přenosu videa:** aktuální datový tok v **MB/s**, **počet přijatých obrázků**, aktuální FPS a stav QoS (plný provoz / omezeno).
   - **Stav jednotlivých uzlů:** přehledná karta pro `Decosis_ROS2`, `Decosis_gateway` a `Decosis_CID` (`ONLINE` / `DEGRADED` / `OFFLINE`, poslední heartbeat, aktivní alerty).
   - **Ovládání QoS (volitelně):** možnost z webu odeslat NGVA příkaz pro omezení / ukončení omezení přenosu směrem na `Decosis_gateway`.

## Další dokumentace

- [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) – podrobný implementační plán webového serveru, NGVA odběru a metrik.
