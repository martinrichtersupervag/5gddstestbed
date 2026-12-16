# Decosis_gateway

Komponenta **Decosis_gateway** je překladová a řídicí brána mezi 5G mobilním segmentem (`Decosis_ROS2`) a palubní / taktickou sítí postavenou na standardech **NGVA (AEP-4754)** a **PLEVID / GigE Vision**.

> Tento adresář je koncipován jako **samostatný podřízený repozitář** s vlastním životním cyklem (nezávislý na infrastrukturním repozitáři `5Gtestbed`).

## Role v architektuře

```text
[Decosis_ROS2] ──(5G: JPEG 400x400 + KLV)──▶ [Decosis_gateway] ──(Ethernet: PLEVID / GigE Vision + KLV)──▶ [Decosis_CID]
                                                   │ ▲
                                                   ▼ │ (NGVA DDS: stav pro HUMS / QoS příkazy)
                                              [NGVA / HUMS]
```

### Klíčové funkce
1. **Příjem 5G streamu:** Přijímá testovací obrazový stream (1 Hz, 400×400 px) a KLV/KVL metadata (3 souřadnice na snímek) z `Decosis_ROS2`.
2. **Přenos videa po Ethernetu podle PLEVID (GigE Vision):** Převádí příchozí snímky a KLV metadata na standardní **GigE Vision / PLEVID** video stream (GVSP / GVCP) šířený po téže Ethernetové síti směrem k `Decosis_CID` (viz [Provázání PLEVID a NGVA v ČOS.pdf](./Provázání%20PLEVID%20a%20NGVA%20v%20ČOS.pdf)).
3. **NGVA DDS uzel (podle `IDL_FILES`):**
   - **Publikuje** zprávy o svém stavu (health / status / stav spojení s `Decosis_ROS2`, statistiky toku přes 8s klouzavé okno pro přesný výpočet `0.25 Hz` i `1.0 Hz` a aktivní QoS stav) pro zobrazení na **HUMS**.
   - **Odebírá (subscribe)** řídicí pokyny pro **omezení přenosu** (`THROTTLE` → publikuje NGVA Caution alert `QoS traffic throttling active (0.25 Hz)`), **ukončení omezení** (`RESUME` → alert vyčistí) a **blokování / odblokování uzlu** (`BLOCK` / `UNBLOCK` z HUMS).
   - **Sleduje stav `Decosis_CID` (přes NGVA):** Pokud `Decosis_CID` nefunguje nebo přejde do stavu `BLOCKED`, `Decosis_gateway` **okamžitě zastaví publikaci video streamu** a hlásí do NGVA Alert: **`"no connection Decosis CID"`**. (Filtruje CycloneDDS `InvalidSample`.)

## Podklady v adresáři

- [FUNCTION.MD](./FUNCTION.MD) – stručný přehled výsledné činnosti komponenty a souborů.
- [Provázání PLEVID a NGVA v ČOS.pdf](./Provázání%20PLEVID%20a%20NGVA%20v%20ČOS.pdf) – metodika a vazba mezi video normou PLEVID (GigE Vision) a datovým modelem NGVA v ČOS.
- [IDL_FILES/](./IDL_FILES/) – NGVA datový model (zejména moduly `Video_1.0`, `LDM_Common_1.0`, `Alarms_1.0`, `Arbitration_1.0` a další).
- [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) – podrobný implementační plán po fázích.
