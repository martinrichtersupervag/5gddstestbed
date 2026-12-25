# Implementační plán – Decosis_CID

## Cíl

Implementovat uzel **Decosis_CID**, který přijímá PLEVID (GigE Vision) video + KLV z `Decosis_gateway`, publikuje svůj NGVA stav (včetně QoS metrik) pro HUMS a generuje standardizované zprávy o rozpoznaných objektech podle **STANAG 4676** (zatím s deterministickým/mock detektorem 3 základních typů objektů připraveným na budoucí AI model).

## Fáze implementace

### Fáze 1: Příprava NGVA a STANAG 4676 datových kontraktů
1. Nastudovat datové struktury z `IDL_FILES/` (`Video_1.0`, `Video_Tracking_1.0`, `Tactical_Sensor_1.0`, `LDM_Common_1.0`) a podklady NGVA (`AEP-4754`) + STANAG 4676 (`AEDP-12`).
2. Vygenerovat DDS typy z `IDL_FILES/` pro cílový jazyk.
3. Navrhnout STANAG 4676 datový výstup (Track / TrackInformation / ObjectType) pro 3 základní typy objektů:
   - `tank` (obrněné vozidlo / Tank)
   - `autobus` (civilní vozidlo / Bus)
   - `clovek` (osoba / Person)

### Fáze 2: PLEVID (GigE Vision) příjemce videa a KLV
1. Implementovat GigE Vision / PLEVID klienta (GVCP discovery & control + GVSP příjem rámců) napojeného na `Decosis_gateway`.
2. Extrahovat obrazový snímek (400×400 px) a příslušná KLV metadata (3 souřadnice).
3. Sledovat statistiky příjmu (skutečné FPS, zpoždění mezi snímky, výpadky rámců) pro QoS reporting.

### Fáze 3: Abstraktní rozhraní detektoru (Mock pro budoucí AI)
1. Definovat čisté rozhraní `ObjectDetector.detect(frame, klv_metadata) -> list[DetectedObject]`.
2. Implementovat výchozí testovací (mock) detektor:
   - Např. podle dominantní barvy testovacího snímku (`cervena.jpg` → `tank`, `modra.jpg` → `autobus`, `zelena.jpg` → `clovek`) přiřadí jednu ze 3 základních tříd a naváže ji na souřadnice z KLV metadat.
   - Rozhraní zůstane zcela oddělené od transportu, aby šlo v budoucnu bez zásahu do NGVA/STANAG vrstvy nahradit libovolným AI modelem.

### Fáze 4: STANAG 4676 Publisher, NGVA HUMS/QoS a hlídání `Decosis_gateway`
1. **STANAG 4676 Publisher:** Pro každý zpracovaný snímek publikovat zprávu o rozpoznaném objektu (typ objektu z výčtu 3 tříd, časové razítko, souřadnice z KLV, ID stopy/snímku).
2. **NGVA Stavový Publisher (pro HUMS):** Periodicky publikovat stav uzlu `Decosis_CID` včetně QoS parametrů:
   - stav připojení k PLEVID streamu (`OK` / `NO_SIGNAL` / `DEGRADED`),
   - aktuální příjem (FPS, bitrate),
   - detekované QoS omezení nebo ztráta snímků.
3. **Sledování stavu `Decosis_gateway` a Alerting (`Alarms_1.0`):**
   - Přes NGVA odebírat stavové zprávy z `Decosis_gateway`.
   - Pokud `Decosis_gateway` nemá spojení s `Decosis_ROS2`, publikovat NGVA Alert **`"no connection with Decosis video source"`** (a po obnovení spojení alert vyčistit).

### Fáze 5: End-to-End ověření
1. Napojení na běžící `Decosis_gateway` v síti `5Gtestbed`.
2. Ověření příjmu všech 3 barevných snímků (1 Hz), mapování na 3 typy objektů dle STANAG 4676 a kontroly zobrazení stavu + QoS pro HUMS.
3. Ověření chování při spuštění QoS omezení na `Decosis_gateway` (CID musí detekovat změnu FPS/QoS a propsat ji do HUMS stavu).

## Kritéria přijetí (Acceptance Criteria)
- `Decosis_CID` přijímá PLEVID (GigE Vision) stream a extrahuje KLV souřadnice.
- Publikuje NGVA stavové zprávy (včetně QoS) pro HUMS kompatibilně s `IDL_FILES/`.
- Publikuje detekce 3 základních typů objektů (`tank`, `autobus`, `clovek`) podle STANAG 4676 s připraveným rozhraním pro budoucí AI model.
- Sleduje stav `Decosis_gateway` přes NGVA a při ztrátě spojení brány s `Decosis_ROS2` hlásí NGVA Alert `"no connection with Decosis video source"`.
