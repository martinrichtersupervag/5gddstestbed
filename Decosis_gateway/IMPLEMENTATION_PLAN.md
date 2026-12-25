# Implementační plán – Decosis_gateway

## Cíl

Implementovat uzel **Decosis_gateway**, který propojí 5G stream z `Decosis_ROS2` se standardizovaným prostředím **NGVA (DDS)** a **PLEVID (GigE Vision)** po Ethernetu, přičemž bude reportovat stav pro HUMS a dynamicky reagovat na QoS příkazy pro omezení a uvolnění přenosu.

## Fáze implementace

### Fáze 1: Příprava NGVA datového modelu (`IDL_FILES`)
1. Analyzovat příslušné IDL definice v `IDL_FILES/` (zejména `LDM_Common_1.0`, `Video_1.0`, `Alarms_1.0`, `Arbitration_1.0`) a specifikaci v `Provázání PLEVID a NGVA v ČOS.pdf`.
2. Vygenerovat datové typy z IDL pro cílový jazyk/DDS implementaci (CycloneDDS Python/C++).
3. Definovat mapování:
   - stavových zpráv brány (pro HUMS),
   - příkazových témat pro omezení / ukončení omezení přenosu podle QoS,
   - deskriptoru video kanálu (PLEVID stream URI / parametry).

### Fáze 2: Vstupní adaptér z `Decosis_ROS2` (5G příjem)
1. Implementovat přijímač snímků (400×400 px JPEG) a spárovaných KLV metadat (3 souřadnice).
2. Zavést interní frontu/buffer s měřením příchozího FPS, zpoždění a ztrátovosti.

### Fáze 3: Výstupní PLEVID (GigE Vision) vysílač po Ethernetu
1. Implementovat nebo napojit GigE Vision / PLEVID server (GVCP pro řízení a discovery + GVSP pro přenos obrazových rámců a KLV chunků/metadat po Ethernetu směrem na `Decosis_CID`).
2. Zajistit synchronní vložení KLV souřadnic ke každému snímku dle `Provázání PLEVID a NGVA v ČOS.pdf`.
3. Nastavit NGVA publikaci metadat video kanálu (`Video_1.0`), aby `Decosis_CID` znal parametry streamu.

### Fáze 4: NGVA stavové zprávy (HUMS), QoS řízení a hlídání `Decosis_CID`
1. **Publisher stavu pro HUMS:** Periodická publikace stavu brány (online/degraded/throttled, stav spojení s `Decosis_ROS2`, aktuální FPS, datový tok, aktivní QoS profil, stav 5G vstupu a PLEVID výstupu).
2. **Subscriber QoS pokynů:** Odběr příkazů pro:
   - **omezení přenosu** (např. snížení FPS z 1 Hz na nižší frekvenci, omezení bitrate / zahazování nebo snížení kvality, případně přepnutí DSCP / `tc` profilu),
   - **ukončení omezení přenosu** (návrat na plný průtok).
3. **Sledování stavu `Decosis_CID` a Alerting (`Alarms_1.0`):**
   - Přes NGVA odebírat stavové zprávy / heartbeat z `Decosis_CID`.
   - Pokud `Decosis_CID` nefunguje (timeout nebo chybový stav):
     - **okamžitě zastavit / nepublikovat video stream** (PLEVID / GigE Vision),
     - publikovat NGVA Alert **`"no connection Decosis CID"`** (a po obnově `Decosis_CID` alert ukončit a obnovit stream).
4. Propis změny QoS stavu zpět do stavové zprávy pro HUMS a volitelně i signalizace směrem k `Decosis_ROS2`.

### Fáze 5: Testování a integrace
1. Lokální test smyčky `Decosis_ROS2` → `Decosis_gateway` (ověření příjmu 1 Hz snímků + 3 KLV souřadnic).
2. Test QoS příkazů: odeslání příkazu *omezení přenosu* → ověření poklesu toku a změny stavu pro HUMS → odeslání *ukončení omezení* → návrat na plný tok.
3. End-to-end test s `Decosis_CID` po Ethernetu (GigE Vision + NGVA DDS).

## Kritéria přijetí (Acceptance Criteria)
- `Decosis_gateway` přijímá 5G stream z `Decosis_ROS2` a vysílá validní PLEVID (GigE Vision) stream + KLV po Ethernetu.
- Jako NGVA uzel publikuje stavové zprávy čitelné pro HUMS.
- Reaguje na NGVA/QoS subscribe příkazy pro omezení a následné obnovení přenosu.
- Při výpadku `Decosis_CID` (detekovaném přes NGVA) zastaví publikaci PLEVID video streamu a hlásí NGVA Alert `"no connection Decosis CID"`.
