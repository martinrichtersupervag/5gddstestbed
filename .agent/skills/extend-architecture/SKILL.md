---
name: extend-architecture
description: >-
  Use when adding new Decosis/NGVA nodes, distributing nodes onto Raspberry Pi
  or multiple hosts, switching to real 5G, connecting a real camera on Decosis_ROS2,
  or integrating an LLM/AI object detector in Decosis_CID.
---

# Extending the Decosis & 5Gtestbed Architecture

Follow this checklist whenever adding new hardware, nodes, or AI/camera/5G capabilities so existing contracts and DDS isolation stay intact.

## 1. Adding a New NGVA Node
1. Create a module directory (`Decosis_<Name>/`) directly inside the `5Gtestbed` monorepo with `README.md`, `FUNCTION.MD`, `IMPLEMENTATION_PLAN.md`, `AGENTS.md`, `IDL/` (if it uses NGVA DDS), `src/`, and `tests/`.
2. Add the node's IP to `/etc/cyclonedds.xml` `<Peers>` on all NGVA nodes (never enable `AllowMulticast=true`!).
3. Use pure NGVA 1.0 XCDR2 topics (e.g. `Vehicle_Configuration_PSM`, `Alarms_PSM`, `HMI_Presentation_PSM`) with `KeepLast(32)` + `InvalidSample` filtering, and register a static Resource ID in `Decosis_Registry` / `scripts/convert_ngva_idl_xcdr2.py`.
4. Register the node in `Decosis_HUMS` (`state_store.py` + `FUNCTION.MD` hint) and add its status panel in `scripts/generate_dashboards.py`.

## 2. Distributing onto Raspberry Pi / Multiple Hosts
1. Keep all target IPs/ports configurable via CLI flags and env vars (`DECOSIS_GATEWAY_HOST`, `DECOSIS_CID_HOST`, `CYCLONEDDS_URI`).
2. Add dedicated Ansible inventory groups (`[rpi_nodes]`, `[external_5g_nodes]`, `[internal_ngva_nodes]`) in `inventory.ini`; guard Proxmox-specific `pct` tasks so they run only on Proxmox hosts.
3. Ensure ARM64 (`aarch64`) compatibility (pure Python 3 + `cyclonedds`, optional native dependencies isolated behind adapters).

## 3. Switching `Decosis_ROS2` to a Real Camera
1. Implement a camera capture adapter (V4L2 / OpenCV / RTSP / ROS 2 `sensor_msgs/CompressedImage`) producing JPEG bytes + KLV metadata.
2. Keep the exact `DC5G` wire framing (`!4sIII` + KLV + JPEG) toward `Decosis_gateway` so downstream nodes (`Decosis_gateway`, `Decosis_CID`, `Decosis_HUMS`) require zero protocol changes.
3. Keep the synthetic 3-image generator (`generate_assets.py`) available via `--mode test` for CI/regression testing.

## 4. Switching Simulated 5G ↔ Real 5G
1. Keep `Decosis_ROS2` decoupled from Open5GS/UERANSIM internals – route through the 5G interface/modem to `DECOSIS_GATEWAY_HOST:5000` with `DSCP 46` (`IP_TOS=0xb8`).
2. Keep `DDS_ISOLATION_GUARD` on the internal NGVA boundary (`vmbr20`) regardless of whether the external 5G link is simulated or physical.

## 5. Integrating an LLM / AI Model in `Decosis_CID`
1. Implement a new subclass of `ObjectDetector` in `Decosis_CID/src/detector.py` (`detect(jpeg_bytes, klv) -> list[DetectedObject]`).
2. Run inference with a bounded queue/timeout or worker thread so slow LLM/VLM inference **never blocks** the 1 Hz NGVA `NodeStatus` heartbeat (otherwise `Decosis_gateway` will assume `Decosis_CID` died and stop PLEVID streaming!).
3. Map model outputs to STANAG 4676 `TrackReport` classes and keep `MockBasicObjectDetector` as the default for unit tests.
