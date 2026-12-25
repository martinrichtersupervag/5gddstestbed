# Decosis_CID

Komponenta **Decosis_CID** je koncový přijímací a analytický uzel v testovacím řetězci. Přijímá video stream ve standardu **PLEVID (GigE Vision)** z `Decosis_gateway`, vystupuje jako plnohodnotný **NGVA uzel** (reportování stavu a QoS pro HUMS) a publikuje informace o detekovaných objektech podle standardu **STANAG 4676**.

> Tento adresář je koncipován jako **samostatný podřízený repozitář** s vlastním životním cyklem (nezávislý na infrastrukturním repozitáři `5Gtestbed`).

## Role v architektuře

```text
[Decosis_gateway] ──(Ethernet: PLEVID / GigE Vision + KLV)──▶ [Decosis_CID]
                                                                 ├──▶ [HUMS] (NGVA DDS: stav uzlu + QoS)
                                                                 └──▶ [C2 / Tracker] (STANAG 4676: detekované objekty)
```

### Klíčové funkce
1. **Příjemce PLEVID videa (GigE Vision):** Připojuje se k video streamu vysílanému z `Decosis_gateway` po Ethernetu a extrahuje příchozí snímky (400×400 px) spolu s KLV/KVL souřadnicemi.
2. **NGVA uzel (podle `IDL_FILES`):**
   - Publikuje zprávy o svém provozním stavu pro zobrazení na **HUMS** (stejně jako `Decosis_gateway`), včetně aktuálního **QoS stavu** a stabilních statistik příjmu přes 8s klouzavé okno (FPS včetně `0.25 Hz`, průtok, počet přijatých snímků).
   - Přijímá NGVA příkazy `BLOCK` / `UNBLOCK` z HUMS (pro testování výpadku CID) a filtruje CycloneDDS `InvalidSample`.
   - **Sleduje stav `Decosis_gateway` (přes NGVA):** Pokud `Decosis_gateway` hlásí, že nemá spojení se zdrojem `Decosis_ROS2`, `Decosis_CID` publikuje NGVA Alert: **`"no connection with Decosis video source"`**.
3. **Publikace detekovaných objektů podle STANAG 4676 (AEDP-12):**
   - Zpracovává příchozí snímky přes abstraktní rozhraní detektoru.
   - V testovací fázi publikuje **typově 3 základní třídy objektů** (např. `tank`, `autobus`, `clovek`) spolu s KLV souřadnicemi z příchozího snímku.
   - Rozhraní je připraveno pro budoucí napojení AI modelu strojového rozpoznávání obrazu *(samotný AI model není předmětem tohoto projektu)*.

## Podklady v adresáři

- **NGVA (AEP-4754):**
  - `NGVA-ArchitectureApproachEditionA-AEP-4754_VOL_I_EDA_V1_E.pdf`
  - `NGVA-Data_infracstrutureEditionB-AEP-4754_VOL_III_EDB_V1_E.pdf`
  - `NGVA-DataModelEditionB-AEP-4754_VOL_V_EDB_V1_E.pdf`
  - `NGVA-Structure.pdf`
- **STANAG 4676 (AEDP-12):**
  - `STANAG-4676-AEDP-12 EDB V2 E.pdf`
  - `STANAG-4676-AEDP-12.1 EDA V1 E.pdf`
  - `STANAG-4676-EFed02.pdf`
- **Datový model:** [IDL_FILES/](./IDL_FILES/) (`Video_1.0`, `Video_Tracking_1.0`, `Tactical_Sensor_1.0`, `LDM_Common_1.0` a další).
- **Přehled činnosti:** [FUNCTION.MD](./FUNCTION.MD)
- **Implementační plán:** [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md)
