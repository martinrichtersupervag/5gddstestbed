# Implementační plán – Decosis_HUMS

## Cíl

Vytvořit lehký webový server (např. Python FastAPI / Flask + jednoduché HTML/JS UI s automatickým obnovováním přes WebSocket nebo polling), který přes **NGVA DDS** sbírá stavové zprávy a alerty z uzlů `Decosis_ROS2`, `Decosis_gateway` a `Decosis_CID` a zobrazuje je na přehledné stavové stránce.

## Fáze implementace

### Fáze 1: NGVA DDS Subscriber vrstva (`IDL_FILES`)
1. Napojit stejné NGVA datové typy (`LDM_Common_1.0`, `Video_1.0`, `Alarms_1.0`, `Arbitration_1.0`) jako v `Decosis_gateway` a `Decosis_CID`.
2. Implementovat background DDS listener (`ngva_listener.py`), který odebírá:
   - stavové zprávy uzlů (`Decosis_gateway`, `Decosis_CID`, případně `Decosis_ROS2`),
   - telemetrii video přenosu (rychlost v **MB/s**, **počet přijatých obrázků**, FPS, aktivní QoS stav),
   - NGVA Alerty (`"no connection with Decosis video source"`, `"no connection Decosis CID"`).
3. Implementovat detekci timeoutu (watchdog): pokud uzel nepošle stavovou zprávu po definovaný interval (např. > 5 s), označit ho jako `OFFLINE`.

### Fáze 2: Stavový model v paměti a REST / WebSocket API
1. Navrhnout kompaktní in-memory stavový model (`SystemState`) pro webové rozhraní:
   - `video_transfer`: `throughput_mb_s` (MB/s), `received_frames` (počet přijatých obrázků), `fps`, `qos_mode` (`normal` / `throttled`).
   - `nodes`: slovník pro `Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID` (`status`, `last_seen`, `details`).
   - `alerts`: seznam aktivních a nedávných NGVA alertů s časovým razítkem.
2. Vystavit endpointy:
   - `GET /` – hlavní HTML stavová stránka,
   - `GET /api/status` – JSON snímek aktuálního stavu (pro polling každých 1 s nebo WebSocket `/ws/status`),
   - `POST /api/qos/throttle` a `POST /api/qos/resume` *(volitelně)* – odeslání NGVA příkazu pro omezení / obnovení přenosu na `Decosis_gateway`.

### Fáze 3: Webové UI (stavová stránka Decosis)
1. Jednoduchý, přehledný dashboard bez těžkých frontendových závislostí:
   - **Horní souhrn přenosu videa:** velký ukazatel **MB/s** a **počet přijatých obrázků**, indikátor aktivního QoS režimu.
   - **Karty uzlů (`Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID`):** barevný stav (`ONLINE` zelená, `DEGRADED` oranžová, `OFFLINE` červená) a poslední aktualizace.
   - **Panel aktivních alertů:** zvýraznění alertů `"no connection with Decosis video source"` a `"no connection Decosis CID"` při výpadku některé části řetězce.

### Fáze 4: Nasazení a ověření v `5Gtestbed`
1. Nasazení na `monitor-node` (`192.168.20.14`) nebo vyhrazený port (např. `8080`, s volitelným port-forwardingem na `192.168.0.233:8080`).
2. Test normálního provozu (1 Hz obrázky 400×400 px → kontrola zobrazení MB/s, počítadla obrázků a zeleného stavu všech 3 uzlů).
3. Test výpadků:
   - zastavení `Decosis_ROS2` → ověření alertu `"no connection with Decosis video source"` v HUMS,
   - zastavení `Decosis_CID` → ověření alertu `"no connection Decosis CID"` a zastavení video streamu na bráně.

## Kritéria přijetí (Acceptance Criteria)
- Webový server je dostupný v prohlížeči a zobrazuje aktuální přenos videa v **MB/s** a **počet přijatých obrázků**.
- Zobrazuje stav uzlů `Decosis_ROS2`, `Decosis_gateway` a `Decosis_CID` na základě NGVA zpráv.
- Správně a včas zobrazuje výpadky a NGVA alerty (`"no connection with Decosis video source"`, `"no connection Decosis CID"`).
