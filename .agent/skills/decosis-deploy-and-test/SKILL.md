---
name: decosis-deploy-and-test
description: >-
  Use when modifying, testing, deploying, or committing any of the Decosis
  component repositories (Decosis_ROS2, Decosis_gateway, Decosis_CID, Decosis_HUMS).
---

# Decosis Components – Build, Test & Deploy

## Repository Mapping
- `Decosis_ROS2/` (`origin/main` → `Decosis_ROS`) → CT `202` (`ros2-node`, `192.168.20.12`, `/opt/decosis/Decosis_ROS2/`)
- `Decosis_gateway/` (`origin/main` → `Decosis_Gateway`) → CT `201` (`dds-node`, `192.168.20.11`, `/opt/decosis/Decosis_gateway/`)
- `Decosis_CID/` (`origin/main` → `Decosis_CID`) → CT `204` (`monitor-node`, `192.168.20.14`, `/opt/decosis/Decosis_CID/`)
- `Decosis_HUMS/` (`origin/main` → `Decosis_HUMS`) → CT `204` (`monitor-node`, `192.168.20.14:8080`, `/opt/decosis/Decosis_HUMS/`)
- `Decosis_HMI/` (`origin/main` → `Decosis_HMI`) → CT `204` (`monitor-node`, `192.168.20.14:8090`, `/opt/decosis/Decosis_HMI/`)

## Mandatory Steps
1. **Run unit tests locally before deploying:**
   ```powershell
   python -m unittest discover -s Decosis_ROS2\tests -v
   python -m unittest discover -s Decosis_gateway\tests -v
   python -m unittest discover -s Decosis_CID\tests -v
   python -m unittest discover -s Decosis_HUMS\tests -v
   ```
2. **Preserve CycloneDDS invariants:**
   - No `from __future__ import annotations` in modules defining `IdlStruct`.
   - Use `Qos(Policy.History.KeepLast(32))`, `take(N=64)`, and filter `InvalidSample`.
   - Keep 8s sliding window (`deque`) for FPS/rate in `Decosis_gateway` and `Decosis_CID`.
   - Keep all in-memory track/history collections bounded (e.g. `MAX_HISTORY = 100` in `Decosis_HMI/src/hmi_state_store.py`; never re-introduce unbounded per-`track_id` dicts).
3. **Deploy updated files (including `FUNCTION.MD` into CT `204:/opt/decosis/<Node>/FUNCTION.MD`):**
   - Upload via `scp` (never pipe UTF-8 text through PowerShell `| ssh`, which corrupts Czech characters).
   - Push into containers with `pct push` and restart using `pkill -f '[d]ecosis_...'` + `nohup python3 -u ... </dev/null >/var/log/decosis_*.log 2>&1 &` with `CYCLONEDDS_URI=file:///etc/cyclonedds.xml`.
4. **Verify live end-to-end:**
   - `GET http://192.168.100.6:8080/api/status` → all 4 nodes `ONLINE`, `overall_status: "OK"`, `alerts: []`.
   - `POST /api/qos/throttle` → `fps ~ 0.25`, Caution alert active → `POST /api/qos/resume` → alert cleared.
   - `GET http://192.168.100.6:8080/metrics` → Prometheus metrics OK.
5. **Update `FUNCTION.MD` and `README.md` if behavior changed, then commit & push inside the respective sub-repo.**
