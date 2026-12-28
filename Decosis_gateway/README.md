# Decosis_gateway

Komponenta **Decosis_gateway** je přímou součástí monorepa `5Gtestbed` (`5gddstestbed.git`). Slouží jako překladová a řídicí brána mezi externím 5G segmentem (`Decosis_ROS2`) a interní sítí postavenou na standardech **NGVA 1.0 XCDR2 (AEP-4754)** a **PLEVID / GigE Vision**.

## Role v architektuře

```text
[Decosis_ROS2] ──(5G: DC5G TCP 5000)──▶ [Decosis_gateway] ──(Ethernet: PLEVID/GVSP UDP 5100)──▶ [Decosis_CID]
                                           │ ▲  (ID 2001 + proxy 3001)
                                           ▼ │  (NGVA 1.0 XCDR2: Video_1.0, Alarms_1.0, Vehicle_Configuration_1.0)
                                      [HUMS / Registry]
```

### Klíčové funkce
1. **Příjem 5G streamu a proxy `3001`:** Přijímá `DC5G` TCP `5000` (JPEG 400×400 px + KLV) z `Decosis_ROS2` a zastupuje tento zdroj v NGVA doméně jako **Resource ID `3001`** (`P_Video_PSM::C_Actual_Video_Source`, `P_Vehicle_Configuration_PSM::C_Actual_Resource`).
2. **PLEVID / GigE Vision (UDP `5100`):** Převádí příchozí snímky a KLV na standardní GVSP pakety (`Data Leader` → `Data Payload` → `Data Trailer` s KLV chunkem) směrem k `Decosis_CID` (viz [Provázání PLEVID a NGVA v ČOS.pdf](./Provázání%20PLEVID%20a%20NGVA%20v%20ČOS.pdf)).
3. **NGVA 1.0 XCDR2 uzel (Resource ID `2001`):**
   - Publikuje `C_Actual_Resource` (`2001` i proxy `3001`), `C_Actual_Video_Source` (`3001`), `C_Actual_Video_Stream`, `C_Statistics` (8s klouzavé okno), `C_Alarm_Condition_Specification` a `C_Actual_Alarm` (`Policy.DataRepresentation(use_xcdrv2_representation=True)`, při ukončení volá `dispose`).
   - Odebírá řídicí příkazy `C_Actual_Video_Stream_setFrameRate` (`THROTTLE` `0.25 Hz` / `RESUME` `1.0 Hz`), `cancelVideoStream` a `requestVideoStream` (pro `2001` i proxy `3001`).
   - Sleduje `Decosis_CID` (`2101`, včetně XCDR2 `dispose`): při výpadku nebo `Off` (`BLOCKED`) okamžitě zastaví publikaci PLEVID streamu a hlásí `C_Actual_Alarm` **`"no connection Decosis CID"`**.

## Podklady a testy

- [IDL/](./IDL/) – XCDR2 schémata potřebná pro tento uzel (`LDM_Common.idl`, `Vehicle_Configuration_PSM.idl`, `Video_PSM.idl`, `Alarms_PSM.idl`). Vygenerované Python balíčky jsou v `src/P_*/` (+ `src/ngva_xcdr2_common.py`).
- [Provázání PLEVID a NGVA v ČOS.pdf](./Provázání%20PLEVID%20a%20NGVA%20v%20ČOS.pdf)
- [FUNCTION.MD](./FUNCTION.MD) | [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md)
- **Unit testy:** `python -m unittest discover -s Decosis_gateway/tests -v`
