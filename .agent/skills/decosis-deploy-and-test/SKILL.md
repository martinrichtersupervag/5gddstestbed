---
name: decosis-deploy-and-test
description: >-
  Use when modifying, testing, deploying, or committing any of the Decosis
  components inside the 5Gtestbed monorepo (Decosis_ROS2, Decosis_gateway,
  Decosis_CID, Decosis_HUMS, Decosis_HMI, Decosis_Registry).
---

# Decosis Components – Build, Test & Deploy

## Component Mapping (monorepo `5Gtestbed`, `origin/master` / `forgejo/master`)
- `Decosis_ROS2/` → CT `202` (`ros2-node`, `192.168.20.12`, `/opt/decosis/Decosis_ROS2/`)
- `Decosis_gateway/` → CT `201` (`dds-node`, `192.168.20.11`, `/opt/decosis/Decosis_gateway/`)
- `Decosis_CID/` → CT `204` (`monitor-node`, `192.168.20.14`, `/opt/decosis/Decosis_CID/`)
- `Decosis_HUMS/` → CT `204` (`monitor-node`, `192.168.20.14:8080`, `/opt/decosis/Decosis_HUMS/`)
- `Decosis_HMI/` → CT `204` (`monitor-node`, `192.168.20.14:8090`, `/opt/decosis/Decosis_HMI/`)
- `Decosis_Registry/` → CT `205` (`registry-node`, `192.168.20.15:9107`, `/opt/decosis/Decosis_Registry/`)

## Mandatory Steps
1. **Run unit tests locally before deploying:**
   ```powershell
   python -m unittest discover -s Decosis_ROS2\tests -v
   python -m unittest discover -s Decosis_gateway\tests -v
   python -m unittest discover -s Decosis_CID\tests -v
   python -m unittest discover -s Decosis_HUMS\tests -v
   python -m unittest discover -s Decosis_HMI\tests -v
   python -m unittest discover -s Decosis_Registry\tests -v
   python -m unittest discover -s tests -v
   ```
2. **Preserve CycloneDDS & XCDR2 invariants:**
   - Per-node XCDR2 layout: `Decosis_*/IDL/*.idl` → `Decosis_*/src/P_*` + `ngva_xcdr2_common.py` (regenerated via `python scripts/convert_ngva_idl_xcdr2.py`).
   - No `from __future__ import annotations` in modules defining `IdlStruct`.
   - Use `Qos(Policy.History.KeepLast(32))`, `take(N=64)`, and filter `InvalidSample`.
   - Keep 8s sliding window (`deque`) for FPS/rate in `Decosis_gateway` and `Decosis_CID`.
   - Keep all in-memory track/history collections bounded (e.g. `MAX_HISTORY = 100` in `Decosis_HMI/src/hmi_state_store.py`; never re-introduce unbounded per-`track_id` dicts).
3. **Commit, push, and deploy via Git workflow (no direct server edits / ad-hoc `scp` patches):**
   - Update `FUNCTION.MD` and `README.md` if behavior changed, then commit & push in the `5Gtestbed` monorepo (`origin` / `forgejo`).
   - On the target Proxmox host / containers, pull via `git pull` (switch `./set_isolation_mode.sh maintenance` temporarily if needed, then back to `strict`) and re-run Ansible (`site.yml` / `ansible/deploy.yml`) or restart the updated service with `CYCLONEDDS_URI=file:///etc/cyclonedds.xml`.
4. **Verify live end-to-end:**
   - `GET http://192.168.100.6:8080/api/status` → all nodes `ONLINE`, `overall_status: "OK"`, `alerts: []`.
   - `POST /api/qos/throttle` → `fps ~ 0.25`, Caution alert active → `POST /api/qos/resume` → alert cleared.
   - `GET http://192.168.100.6:8080/metrics` → Prometheus metrics OK.
