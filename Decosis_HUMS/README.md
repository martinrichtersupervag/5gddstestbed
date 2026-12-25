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
2. **Webový server se stavovou stránkou systému Decosis (`http://192.168.0.233:8080`):**
   - **Přehled přenosu videa:** aktuální datový tok s automatickým přepínáním jednotek (**MB/s → kB/s → B/s**), **počet přijatých obrázků**, stabilní **FPS** (včetně `0.25 Hz`) a stav QoS (`PLNÝ` / `OMEZENO`).
   - **Stav jednotlivých uzlů:** karty pro `Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID` i vlastní stav **`Decosis_HUMS`** (`ONLINE` / `DEGRADED` / `BLOCKED` / `OFFLINE`), každá s nápovědou (hint/tooltip) načítanou z příslušného `FUNCTION.MD`.
   - **Ovládací prvky (přepínací tlačítka):**
     - jedno přepínací QoS tlačítko (`Omezit přenos (QoS 0.25 Hz)` ↔ `Ukončit omezení (Plný přenos)`),
     - přepínací tlačítka `Zablokovat` / `Odblokovat` pro `Decosis_ROS2`, `Decosis_gateway` a `Decosis_CID`.
   - **Panel NGVA Alerty:** zobrazuje posledních 5 alertů se scrollbarem pro historii až **100 záznamů** (včetně `[VYČIŠTĚNO]`), ukazatel **Doba od posledního Alertu** a přepínací tlačítko **Pozastavit výpis / Obnovit výpis**.

## Další dokumentace

- [FUNCTION.MD](./FUNCTION.MD) – stručný přehled výsledné činnosti komponenty a souborů.
- [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) – podrobný implementační plán webového serveru, NGVA odběru a metrik.
