# Implementační plán – Decosis_ROS2

## Cíl

Vytvořit lehký ROS 2 Humble uzel (Python / C++), který v testovacím režimu generuje a odesílá obrazová data (3× 400×400 px JPEG, 1 Hz) spolu s KLV/KVL souřadnicemi přes 5G síť do `Decosis_gateway`, a je připravený respektovat pokyny pro omezení přenosu (QoS throttling).

## Fáze implementace

### Fáze 1: Příprava testovacích dat a KLV generátoru
1. Vytvořit složku `assets/` a vygenerovat 3 testovací obrázky **400×400 px**:
   - `cervena.jpg` (červená plocha)
   - `modra.jpg` (modrá plocha)
   - `zelena.jpg` (zelená plocha)
2. Implementovat generátor KLV metadat (`klv_generator.py`):
   - Pro každý odesílaný snímek vygeneruje unikátní sadu **3 náhodných souřadnic** (např. `(lat, lon, alt)` nebo `(x, y, z)` vázaných na `frame_id` a `timestamp_ns`).
   - Serializace do kompaktního KLV paketu (MISB ST 0601 / testovací JSON-in-KLV obálka pro snadné ladění v 1. fázi).

### Fáze 2: ROS 2 Publisher a přenos přes 5G
1. Vytvořit ROS 2 balíček `decosis_ros2_streamer`:
   - Časovač na **1.0 Hz** (1 snímek za sekundu, cyklicky `cervena` → `modra` → `zelena`).
   - Publikování obrazu (`sensor_msgs/CompressedImage` nebo přímý RTP/UDP/HTTP/DDS transport směrem na `Decosis_gateway`).
   - Publikování KLV metadat s identickým `frame_id` a `timestamp_ns` pro přesné párování na bráně.
2. Nastavit CycloneDDS / DSCP značkování paketů (např. DSCP `46` pro prioritní tok `5QI 82` nebo default `5QI 9` pro testování degradace).

### Fáze 3: Reakce na QoS omezení
1. Připravit konfigurační/řídicí vstup (parametr nebo řídicí topic z `Decosis_gateway`) pro dynamickou změnu:
   - snížení snímkové frekvence (např. `1 Hz` → `0.2 Hz`) nebo kvality JPEG při aktivním omezení QoS,
   - návrat na plný režim po ukončení omezení.

### Fáze 4: Ověření v 5Gtestbedu
1. Nasazení na `ros2-node` (`192.168.20.12`).
2. Ověření průchodu paketů přes `gateway-node` (`192.168.20.13`) pomocí `tcpdump` a kontrola metrik v Grafaně.
3. Kontrola párování snímek + 3 KLV souřadnice na vstupu `Decosis_gateway`.

## Kritéria přijetí (Acceptance Criteria)
- `Decosis_ROS2` stabilně odesílá 1 snímek/s (střídání červená/modrá/zelená, 400×400 px).
- Každý snímek nese jinou trojici souřadnic (KLV) spárovanou s časovým razítkem snímku.
- Provoz prochází přes 5G bránu (`192.168.20.13`) bez ztráty synchronizace mezi obrazem a KLV.
