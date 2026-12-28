# Decosis_ROS2

Komponenta **Decosis_ROS2** je přímou součástí monorepa `5Gtestbed` (`5gddstestbed.git`). Představuje externí zdrojovou část (senzor / ROS 2 uzel) v testovacím řetězci pro přenos obrazu a KLV metadat přes privátní 5G síť do brány `Decosis_gateway`.

## Role v architektuře

```text
[Decosis_ROS2] ──(5G: DC5G TCP 5000, DSCP 46)──▶ [Decosis_gateway] ──(PLEVID/GVSP UDP 5100)──▶ [Decosis_CID]
  ros2-node (CT 202, externí segment)              dds-node (CT 201, NGVA proxy ID 3001)           monitor-node (CT 204)
```

- **Vstup (testovací fáze):** 3 statické obrázky **400×400 px** (`cervena.jpg`, `modra.jpg`, `zelena.jpg`) rotované s frekvencí **1 Hz**.
- **Metadata:** KLV blok obsahující **3 odlišné náhodné WGS84 souřadnice** pro každý snímek.
- **Výstup:** TCP stream (`DC5G` framing, port `5000`, `DSCP 46` / `5QI 82`) směrovaný přes `gateway-node` (`192.168.20.13`) do `Decosis_gateway`.
- **Hranice NGVA:** `Decosis_ROS2` nemá žádné přímé NGVA DDS účastníky ani vlastní složku `IDL/`. Na interní NGVA 1.0 XCDR2 sběrnici jej zastupuje `Decosis_gateway` jako **proxy Resource ID `3001`** (`P_Video_PSM::C_Actual_Video_Source` a `P_Vehicle_Configuration_PSM::C_Actual_Resource`). Případné blokování z `Decosis_HUMS` (`cancelVideoStream(3001)`) provádí přímo `Decosis_gateway`.

## Prostředí a testy

- **Cílový uzel:** `ros2-node` (`192.168.20.12`, Ubuntu 22.04, ROS 2 Humble, CycloneDDS).
- **Unit testy:** `python -m unittest discover -s Decosis_ROS2/tests -v`

## Další dokumentace

- [FUNCTION.MD](./FUNCTION.MD) – stručný přehled výsledné činnosti komponenty a souborů.
- [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) – podrobný implementační plán, datové formáty a testovací scénáře.
