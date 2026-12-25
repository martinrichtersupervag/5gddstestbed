# Decosis_ROS2

Komponenta **Decosis_ROS2** představuje zdrojovou část (senzor / ROS 2 uzel) v testovacím řetězci pro přenos obrazu a metadat přes privátní 5G síť do DDS/NGVA brány (`Decosis_gateway`) a dále k cílovému uzlu (`Decosis_CID`).

> Tento adresář je koncipován jako **samostatný podřízený repozitář** s vlastním životním cyklem (nezávislý na infrastrukturním repozitáři `5Gtestbed`).

## Role v architektuře

```text
[Decosis_ROS2] ──(5G síť: video + KLV/KVL metadata)──▶ [Decosis_gateway] ──(Ethernet PLEVID / GigE Vision + NGVA DDS)──▶ [Decosis_CID]
  ros2-node                                                dds-node / gateway                                                CID / HUMS
```

- **Vstup (testovací fáze):** 3 statické testovací obrázky o rozlišení **400×400 px** (`cervena.jpg`, `modra.jpg`, `zelena.jpg`) rotované s frekvencí **1 snímek / s (1 Hz)**.
- **Metadata:** Ke každému snímku jsou připojena **KLV (Key-Length-Value)** metadata *(v zadání označeno jako KVL)* obsahující **3 odlišné náhodné souřadnice** (např. GPS / lokální souřadnice cíle/senzoru pro daný snímek).
- **Výstup:** Periodický stream snímků a doprovodných KLV metadat směrovaný přes 5G síť (`gateway-node` v `5Gtestbed`) do uzlu **Decosis_gateway**.
- **NGVA řízení:** Přijímá NGVA příkazy `BLOCK` / `UNBLOCK` z `Decosis_HUMS` (pozastavení/obnovení odesílání pro testování výpadků) a filtruje CycloneDDS `InvalidSample`.

## Požadavky a prostředí

- **Cílový uzel v testbedu:** `ros2-node` (`192.168.20.12`, Ubuntu 22.04, ROS 2 Humble, CycloneDDS).
- **Síťová cesta:** Provoz směrován přes `192.168.20.13` (`gateway-node`), kde je aplikována emulace 5G a QoS profily (`5QI 82` / `5QI 9`).

## Další dokumentace

- [FUNCTION.MD](./FUNCTION.MD) – stručný přehled výsledné činnosti komponenty a souborů.
- [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) – podrobný implementační plán, datové formáty a testovací scénáře.
