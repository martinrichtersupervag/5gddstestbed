---
description: Pravidla pro správu více repozitářů a budoucí distribuované nasazení na více strojů (Proxmox + Raspberry Pi).
---

# Monorepo správa a distribuované nasazení (Proxmox + Raspberry Pi)

## Struktura repozitářů
- `5Gtestbed` (`origin/master`, `forgejo/master` – `5gddstestbed.git`) – jednotné **monorepo** obsahující infrastrukturu, Ansible (`site.yml`, `ansible/`), `testbed.yml`, Proxmox skripty, izolaci DDS, Prometheus/Grafana dashboardy, `.agent/` a všechny testované uzly:
  - `Decosis_ROS2/`
  - `Decosis_gateway/`
  - `Decosis_CID/`
  - `Decosis_HUMS/`
  - `Decosis_HMI/`
  - `Decosis_Registry/` (NGVA Registry Service / PCRS démon, CT `205`, `192.168.20.15:9107`)
- `SCTEST217/` → jediný samostatný repozitář (platforma Vrstvy 2 – orchestrátor a FAIR datové jádro Kadi4Mat), ignorovaný v `5Gtestbed/.gitignore`.
- **Výsledky měření a Jupyter notebooky se do `5Gtestbed` neukládají:**
  - Výsledky běhů, grafy a screenshoty patří do `SCTEST217` / **Kadi4Mat** (`01-bronze` / `02-silver` / `03-gold`).
  - Zdrojové `.ipynb` šablony patří do **Forgejo (`CT 314`)** / sdíleného **JupyterLab (`CT 315`)**.
- Každý další budoucí Decosis/NGVA uzel přidat přímo jako podsložku do monorepa (`README.md`, `FUNCTION.MD`, `IMPLEMENTATION_PLAN.md`, `tests/`).

## Pravidla pro distribuci na více počítačů / Raspberry Pi
1. **Žádné natvrdo zadrátované IP adresy ani cesty v aplikačním kódu:**
   - Všechny cílové hosty/porty musí mít výchozí hodnotu přepisovatelnou přes CLI parametry a env proměnné (`DECOSIS_GATEWAY_HOST`, `DECOSIS_CID_HOST`, `CYCLONEDDS_URI`, atd.).
2. **Architektonická nezávislost (`amd64` + `arm64` / Raspberry Pi):**
   - Preferovat čistý Python 3 + `cyclonedds`; pokud uzel vyžaduje těžké knihovny (kamera, LLM/AI), izolovat je do volitelného modulu/adapteru, aby základní unit testy běžely i bez GPU/kamery.
3. **Ansible inventory:**
   - Pro nové fyzické stroje (Raspberry Pi, samostatné PC) používat dedikované skupiny v `inventory.ini` (např. `[rpi_nodes]`, `[external_5g_nodes]`, `[internal_ngva_nodes]`), aby `pct` příkazy běžely jen pro Proxmox LXC, zatímco konfigurace služeb a CycloneDDS `Peers` fungovala jednotně napříč všemi stroji.

## Nasazení a zákaz přímých úprav na serverech
- Veškeré úpravy se provádějí **výhradně lokálně**, lokální repozitář se **commitne a pushne** do vzdáleného repozitáře (GitHub / Forgejo) a na cílovém serveru se provádí **pouze `git pull`**.
- **Přímé úpravy souborů na serveru (např. přes SSH/`scp`/`rsync` ad-hoc patch) nejsou povoleny.**
