---
description: Kontrakty interního segmentu za gateway (Decosis_gateway, PLEVID/GigE Vision, čisté NGVA 1.0 XCDR2 DDS, Decosis_CID, Decosis_HUMS, Decosis_HMI, Decosis_Registry).
---

# Interní segment – za `Decosis_gateway` (NGVA 1.0 XCDR2 + PLEVID)

## Datové a protokolové kontrakty
1. **PLEVID / GigE Vision (GVSP po Ethernetu, UDP `5100`):**
   - `Decosis_gateway` balí příchozí JPEG + KLV do standardních GVSP paketů: Data Leader (`0x01`) → Data Payload (`0x03`, max 1200 B) → Data Trailer (`0x02` s KLV chunkem).
   - `Decosis_ROS2` komunikuje výhradně v externím 5G segmentu (`DC5G` TCP `5000`, `DSCP 46`) a nemá žádné přímé NGVA DDS účastníky.
2. **Čistá NGVA 1.0 XCDR2 DDS schémata (`Decosis_*/IDL/*.idl` → `Decosis_*/src/P_*`):**
   - Ze zdrojového repozitáře `IDL_FILES.git` generuje skript `scripts/convert_ngva_idl_xcdr2.py` každému NGVA uzlu do `Decosis_<Node>/IDL/` **výhradně jím potřebné** XCDR2 `.idl` specifikace (`@appendable` na všech `struct`/`enum`, `@nested` na pomocných strukturách `T_*`, `@key` na `A_sourceID` / `A_recipientID` v top-level `C_*`), maže nepoužívané `IDL_FILES/` a kompiluje přes `idlc` odpovídající Python balíčky přímo do `Decosis_<Node>/src/P_*` + `ngva_xcdr2_common.py`.
   - Všechny DDS endpointy používají `Policy.DataRepresentation(use_xcdrv2_representation=True)` (`DELIMITED_CDR2` / `0x0009` s `DHEADER`) a při ukončení volají `writer.dispose(...)` nad svými `@key` instancemi.
   - Mapování uzlů na oficiální NGVA 1.0 domény a DDS topicy (`P_<Module>_PSM__C_<Class>`):
     - **`Decosis_Registry` (`1001`, `Vehicle_Configuration_1.0` + `Alarms_1.0`):** `C_Registry_Service`, `C_Actual_Resource`, `C_Registry_Service_requestResourceId`, `C_Registry_Service_resourceIdMapping`, `C_Actual_Resource_supplyResourceId`, `C_Actual_Resource_resetStaticResource`, `C_Actual_Configured_Vehicle_reportIdConflict`, `C_Actual_Alarm`.
     - **`Decosis_gateway` (`2001` + proxy `3001` pro `Decosis_ROS2`, `Video_1.0` + `Vehicle_Configuration_1.0` + `Alarms_1.0`):** publikuje `C_Actual_Resource` (`2001` i proxy `3001`), `C_Actual_Video_Source` (`3001`), `C_Actual_Video_Stream`, `C_Statistics`, `C_Alarm_Condition_Specification`, `C_Actual_Alarm`; odebírá `C_Actual_Resource` (`2101`), `C_Actual_Video_Stream_setFrameRate`, `C_Actual_Video_Stream_cancelVideoStream`, `C_Actual_Video_Stream_requestVideoStream`.
     - **`Decosis_CID` (`2101`, `Video_Tracking_1.0` + `Tactical_Sensor_1.0` + `Navigation_Reference_1.0` + `Routes_1.0` + `Video_1.0` + `Alarms_1.0`):** publikuje `C_Video_Tracker`, `C_Video_Tracked_Object`, `C_Track_Data_VideoFrame`, `C_Detection`, `C_Detection_Location`, `C_Position` (WGS84 `T_Coordinate3DType` v radiánech a metrech), `C_Point_Of_Interest_Or_Feature` (STANAG 4676 / AEDP-12 klasifikace: APP-6(D) `ObjectClass` + STANAG 1241 `ID1241`), `C_Actual_Video_Sink`, `C_Actual_Video_Stream`, `C_Statistics`, `C_Actual_Resource`, `C_Actual_Alarm`.
     - **`Decosis_HUMS` (`1101`, `Alarms_1.0` + `Vehicle_Configuration_1.0` + `Video_1.0` + `Video_Tracking_1.0` + `Routes_1.0`):** odebírá NGVA XCDR2 stavové, alarmové, trackovací a AEDP-12 POI topicy, publikuje vlastní `C_Actual_Resource`, `C_Alarm_Category_Specification` a řídicí příkazy `P_Video_PSM`.
     - **`Decosis_HMI` (`1201`, `HMI_Presentation_1.0` + `Video_Tracking_1.0` + `Routes_1.0`):** publikuje `C_Actual_Resource`, `C_HMI_Application`, `C_Status_Information_Bar`; odebírá `C_Video_Tracked_Object`, `C_Track_Data_VideoFrame`, `C_Position`, `C_Point_Of_Interest_Or_Feature` a `C_Actual_Resource`, exportuje AEDP-12 XML na `/api/tracks/stanag4676.xml`.

## Povinné provozní chování (nesmí se rozbít)
- **Vzájemné hlídání a alerty:**
  - `Decosis_gateway` sleduje `Decosis_CID` (`2101`): při výpadku, XCDR2 `dispose` nebo `Off` (`BLOCKED`) okamžitě zastaví publikaci PLEVID streamu a publikuje `C_Actual_Alarm` `"no connection Decosis CID"`.
  - `Decosis_CID` sleduje `Decosis_gateway` (`2001`): pokud brána nemá aktivní zdroj `3001`, hlásí `C_Actual_Alarm` `"no connection with Decosis video source"`.
- **QoS throttling & blokování:**
  - Při `C_Actual_Video_Stream_setFrameRate(0.25)` brána omezí průtok na `0.25 Hz` a publikuje Caution `C_Actual_Alarm` `QoS traffic throttling active (0.25 Hz)`.
  - Při `cancelVideoStream(3001)` brána zablokuje proxy 5G vstupu `Decosis_ROS2` na hranici NGVA bez přímého DDS spojení do externího 5G segmentu.
  - Výpočet FPS a průtoku v `Decosis_gateway` i `Decosis_CID` používá **8s klouzavé okno (`deque`)**.
