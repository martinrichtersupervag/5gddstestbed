# Decosis_CID

Komponenta **Decosis_CID** je přímou součástí monorepa `5Gtestbed` (`5gddstestbed.git`). Přijímá video stream ve standardu **PLEVID (GigE Vision, UDP `5100`)** z `Decosis_gateway`, vystupuje jako **NGVA 1.0 XCDR2** uzel (Resource ID `2101`) a publikuje detekované objekty i WGS84 polohy pro `Decosis_HUMS` a `Decosis_HMI`.

## Role v architektuře

```text
[Decosis_gateway] ──(PLEVID/GVSP UDP 5100 + KLV)──▶ [Decosis_CID (ID 2101)]
                                                       ├──▶ [Decosis_HUMS (:8080)] (C_Actual_Resource, C_Statistics, C_Actual_Alarm)
                                                       └──▶ [Decosis_HMI (:8090)]  (C_Video_Tracked_Object, C_Detection, WGS84 C_Position)
```

### Klíčové funkce
1. **Příjemce PLEVID videa (GigE Vision):** Přijímá a skládá GVSP pakety z `Decosis_gateway`, extrahuje JPEG (400×400 px) a KLV souřadnice.
2. **Detekce a kategorizace objektů (`ObjectDetector`, STANAG 4676 / AEDP-12):** Abstraktní rozhraní připravené pro budoucí AI/LLM model. Výchozí `MockBasicObjectDetector` klasifikuje 3 třídy dle **AEDP-12 (`ObjectClass` APP-6(D) + `ID1241` STANAG 1241)**:
   - `tank` → `LAND_EQUIPMENT` (`15:120200`), `HOSTILE` / `LAND`, SIDC `10061500001202000000`
   - `autobus` → `LAND_EQUIPMENT` (`15:160303`), `NEUTRAL` / `LAND`, SIDC `10041500001603030000`
   - `clovek` → `DISMOUNTED_INDIVIDUAL` (`27:110000`), `NEUTRAL` / `LAND`, SIDC `10042700001100000000`
3. **NGVA 1.0 XCDR2 publikace (`Video_Tracking_1.0`, `Tactical_Sensor_1.0`, `Navigation_Reference_1.0`, `Routes_1.0`, `Video_1.0`, `Alarms_1.0`):**
   - `C_Video_Tracker`, `C_Video_Tracked_Object` (`T_ObjectType` enum), `C_Track_Data_VideoFrame`.
   - `C_Detection`, `C_Detection_Location` (`A_threatIndicator` odvozený ze `STANAG 1241`).
   - `C_Point_Of_Interest_Or_Feature` (bezztrátový přenos plné klasifikace AEDP-12 `ObjectClass` + `ID1241`).
   - `C_Position` (WGS84 `T_Coordinate3DType` v radiánech a metrech – bez JSON stringu).
   - `C_Actual_Resource`, `C_Actual_Video_Sink`, `C_Actual_Video_Stream`, `C_Statistics` (8s klouzavé okno).
   - Sleduje `Decosis_gateway` (`2001`): při ztrátě zdroje `3001` publikuje `C_Actual_Alarm` **`"no connection with Decosis video source"`**.
   - Reaguje na `cancelVideoStream` / `requestVideoStream` (`BLOCK`/`UNBLOCK`) a při ukončení volá `dispose`.

## Podklady a testy

- [IDL/](./IDL/) – XCDR2 schémata (`LDM_Common`, `Vehicle_Configuration_PSM`, `Video_PSM`, `VideoTracking_PSM`, `Tactical_Sensor_PSM`, `Navigation_Reference_PSM`, `Routes_PSM`, `Alarms_PSM`). Vygenerované Python balíčky jsou v `src/P_*/` (+ `src/ngva_xcdr2_common.py`).
- Normativní PDF podklady NGVA (AEP-4754) a STANAG 4676 (AEDP-12) přímo v adresáři.
- [FUNCTION.MD](./FUNCTION.MD) | [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md)
- **Unit testy:** `python -m unittest discover -s Decosis_CID/tests -v`
