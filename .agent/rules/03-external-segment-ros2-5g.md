---
description: Kontrakty externího segmentu před gateway (Decosis_ROS2, kamera + KLV, simulovaná nebo reálná 5G síť).
---

# Externí segment – před `Decosis_gateway` (ROS 2 + 5G)

## Kontrakt `Decosis_ROS2` → `Decosis_gateway`
- **Transport:** TCP stream (`DECOSIS_GATEWAY_HOST:DECOSIS_GATEWAY_PORT`, výchozí `192.168.20.11:5000`) s DSCP značkováním (`DSCP 46` / `IP_TOS=0xb8` pro `5QI 82 URLLC`).
- **Rámcování (`DC5G`):** 16B hlavička `!4sIII` (`b"DC5G"`, `frame_id`, `klv_len`, `jpeg_len`) + binární KLV paket + JPEG snímek.
- **KLV metadata:** SMPTE-style 16B Universal Key + TLV tagy (`timestamp_ns`, `frame_id`, `image_name`, 3 souřadnice `lat/lon/alt`).

## Příprava na budoucí reálný hardware
1. **Zdroj videa (testovací obrázky → skutečná kamera):**
   - Aktuálně generuje 3 testovací JPEG 400×400 px (`cervena.jpg`, `modra.jpg`, `zelena.jpg`) při 1 Hz.
   - Při přechodu na **skutečnou kameru** (V4L2 / RTSP / ROS 2 `sensor_msgs/CompressedImage`) zachovej identický výstupní `DC5G` wire formát (KLV + JPEG) směrem do `Decosis_gateway`, aby brána ani `Decosis_CID` nevyžadovaly zásah do transportu.
2. **5G síť (simulovaná ↔ reálná):**
   - Simulovaná 5G: `gateway-node` (`192.168.20.13`, Open5GS + UERANSIM + `tc netem`).
   - Reálná 5G: fyzický 5G modem / privátní 5G síť – `Decosis_ROS2` nesmí záviset na interních detailech Open5GS, cílovou adresu brány bere výhradně z `--gateway-host` / `DECOSIS_GATEWAY_HOST`.
3. **Ovládání z HUMS:**
   - `Decosis_ROS2` musí podporovat NGVA příkazy `BLOCK` / `UNBLOCK` (`target_node="Decosis_ROS2"`) pro řízené testování výpadku zdroje.
