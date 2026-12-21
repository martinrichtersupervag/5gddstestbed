---
description: Pravidla pro napojení testbed projektů na univerzální orchestrátor SCTEST217 (testbed.yml, 5 Ansible playbooků, SSH bootstrap, izolace per slot).
---

# Orchestrace přes `SCTEST217` (Multi-Projektový kontrakt)

1. **Oddělení rolí:** `SCTEST217` je univerzální orchestrátor a FAIR datové jádro (Kadi4Mat `01-bronze` / `02-silver` / `03-gold` + Zenodo Sandbox + `/config`, `/targets`, `/runs`). Nesmí v sobě mít natvrdo zadrátovaný `5Gtestbed` ani žádný jiný konkrétní projekt.
2. **Standardní kontrakt projektu (`testbed.yml` + 5 Ansible playbooků):**
   - Každý automaticky spouštěný projekt musí v kořeni repozitáře definovat `testbed.yml` (`roles`, `parameters`, `entry_playbooks`).
   - Povinné vstupní body volané přes `-i <run_dir>/inventory.ini -e @<run_dir>/run_vars.json`:
     - `ansible/provision.yml` (vytvoří bridge `vmbr2<k>` a LXC slot; fyzické uzly `is_lxc=false` jen ověří)
     - `ansible/deploy.yml` (nasadí SW a uzamkne bridge do `strict`)
     - `ansible/run_test.yml` (pasivní PCAP + `dds_qos_auditor.py` + měření)
     - `ansible/collect.yml` (Out-of-Band `fetch` do `{{ run_bundle_dir }}`)
     - `ansible/teardown.yml` (úklid dle `teardown_policy`: `destroy_nodes` | `stop_services` | `keep_running`)
3. **Správa SSH klíčů a inicializace strojů (`/targets`):**
   - Veřejný Ed25519 klíč orchestrátoru se nahrává přes jednorázové heslo (`sshpass -e`, nikdy se neukládá do DB/logu) pomocí čistě POSIX `/bin/sh` skriptu kompatibilního s Proxmox, Linux servery, Raspberry Pi/Banana Pi i **OpenWrt Dropbear** (`/etc/dropbear/authorized_keys`).
4. **Izolace více souběžných slotů:**
   - `vmbr20` zachovává řetězec `DDS_ISOLATION_GUARD` a `/etc/dds_isolation_mode`.
   - Každý další slot (`vmbr21`, `vmbr22`…) má vlastní řetězec `DDS_GUARD_vmbr2<k>` a `/etc/dds_isolation_mode_vmbr2<k>`, aby běhy v `maintenance` nikdy nenarušily izolaci souběžně měřících slotů v `strict`.
5. **Opakovatelnost a compliance:**
   - Každý běh uchovává zmrazenou konfiguraci (`run_vars.json`, `inventory.ini`, `run_manifest.json`, git SHA) a lze jej kdykoli zopakovat s novým názvem přes **`🔁 Zkopírovat / Opakovat`** (`/runs?clone=<run_id>` nebo `POST /api/v1/runs/<id>/clone`, vazba `parent_run_id`).
   - Počítače/kontejnery mimo rozsah testbedu (např. `CT 113` a `CT 120` na `192.168.0.233`) se nikdy nemažou; `CT 120` obsahuje cross-vendor DDS/RTPS benchmarky a má duální rozhraní (`vmbr20` + `vmbr0`), proto se nesmí spouštět.
