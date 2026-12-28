# 5G DDS Testbed

Sada Bash a Ansible skriptů pro automatické vytvoření, konfiguraci, otestování a smazání testovacího clusteru na **Proxmox VE**. Cluster simuluje a měří tok dat (DDS / NGVA 1.0 **XCDR2** / PLEVID / ROS 2) přes privátní 5G síť s řízením kvality služby (QoS) a striktní izolací DDS sběrnice (`DDS_ISOLATION_GUARD`).

## Co cluster obsahuje

Skripty na Proxmoxu vytvoří izolovanou síť (`vmbr20`, `192.168.20.0/24`, bez fyzického uplinku) a LXC kontejnery:

| CT ID | Hostname | IP adresa | OS | Role |
| :---: | --- | --- | --- | --- |
| `201` | `dds-node` | `192.168.20.11` | Debian 12 | **`Decosis_gateway`** (Resource ID `2001` + proxy `3001` pro `Decosis_ROS2`) – příjem 5G TCP `5000`, výstup PLEVID/GVSP UDP `5100`, NGVA 1.0 XCDR2. |
| `202` | `ros2-node` | `192.168.20.12` | Ubuntu 22.04 | **`Decosis_ROS2`** (externí 5G segment, bez přímého NGVA DDS) – ROS 2 Humble, Gazebo Garden, odesílání 400×400 JPEG + KLV přes `gateway-node`, Evaluator Metrics (`:9101`). |
| `203` | `gateway-node` | `192.168.20.13` | Ubuntu 22.04 | **5G Gateway** – Open5GS (5G Core) + UERANSIM (gNB/UE), směrování provozu a emulace QoS (`tc netem`: profily `5QI 82 URLLC` a `5QI 9 Best Effort`). |
| `204` | `monitor-node` | `192.168.20.14` | Debian 12 | **CID, HUMS, HMI & Monitoring** – `Decosis_CID` (`2101`), `Decosis_HUMS` (`1101`, `:8080`), `Decosis_HMI` (`1201`, `:8090`), Prometheus (`:9090`), Grafana (`:3000`), `dds-discovery-exporter` (`:9106`). |
| `205` | `registry-node` | `192.168.20.15` | Debian 12 | **`Decosis_Registry`** (Resource ID `1001`) – NGVA Registry Service (PCRS) dle `Vehicle_Configuration_1.0` (XCDR2), SQLite persistence, `/status` a `/metrics` (`:9107`). |

Veškerý provoz mezi `ros2-node` a `dds-node` je směrován přes `gateway-node` (simulovaná 5G síť + `tc netem`). Interní segment za `Decosis_gateway` používá **čisté NGVA 1.0 XCDR2** topicy (`@appendable`, `@nested`, `@key`, `Policy.DataRepresentation(use_xcdrv2_representation=True)`).

---

## Webové stránky a přehledy za běhu testbedu

Po spuštění clusteru jsou dostupné živé webové stránky (přes DNAT na Proxmox hostiteli, např. `http://192.168.0.233:<port>` nebo `http://192.168.100.6:<port>`):

| Služba | Port | Kde běží | Co zobrazuje / umožňuje |
| --- | :---: | --- | --- |
| **Decosis HUMS** *(technický dohled a zdraví uzlů)* | `:8080` | `monitor-node` | Živý stav uzlů (`ONLINE`/`DEGRADED`/`BLOCKED`/`OFFLINE`) s nápovědou z `FUNCTION.MD` (`Decosis_Registry`, `Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID`, `Decosis_HUMS`, `Decosis_HMI`), datový tok videa (`MB/s` → `kB/s` → `B/s`), počet přijatých snímků, stabilní FPS (8s okno), **historie NGVA alertů** (až 100 záznamů, pauza, doba od posledního alertu), tabulka posledních detekcí a **ovládací tlačítka** (`QoS 0.25 Hz` ↔ plný přenos, `Zablokovat`/`Odblokovat` uzly včetně proxy `3001`). API: `/api/status`, `/metrics`. |
| **Decosis HMI** *(taktická mapa detekcí z CID)* | `:8090` | `monitor-node` | Taktický displej pro obsluhu vozidla napojený na `Decosis_CID` (`P_VideoTracking_PSM::C_Video_Tracked_Object` a WGS84 `P_Navigation_Reference_PSM::C_Position`). Obsahuje **interaktivní SVG mapu detekovaných poloh (KLV souřadnice)**, počty cílů podle třídy (`tank`, `autobus`, `clovek`), frekvenci detekcí, filtrování podle třídy a historii detekcí. API: `/api/status`, `/api/tracks`, `/health`, `/metrics`. |
| **Grafana** | `:3000` | `monitor-node` | Přehledové, síťové, per-node a DDS Discovery dashboardy (izolace, úniky RTPS, `Participants`/`Writers`/`Readers`, `QoS Mismatches`, CPU/RAM/síť). |
| **Prometheus** | `:9090` | `monitor-node` | Časová řada všech metrik a alertovacích pravidel (`alert_rules.yml`). |
| **Testbed Evaluator Metrics** | `:9101` | `ros2-node` | Prometheus metriky z validátoru/evaluátoru na `ros2-node`. |
| **DDS Isolation Guard** *(interní)* | `192.168.20.1:9105` | Proxmox hostitel | Stav izolace `vmbr20` (`dds_external_rtps_observed_total` musí být vždy `0`, `dds_leak_blocked_total`). |
| **DDS Discovery Exporter** *(interní)* | `192.168.20.14:9106` | `monitor-node` | Dynamická CycloneDDS discovery, QoS mismatch (včetně `XCDR1`/`XCDR2` reprezentace) a pasivní NGVA XCDR2 tapy. |
| **Decosis Registry** *(interní)* | `192.168.20.15:9107` | `registry-node` | JSON `/status` a Prometheus `/metrics` (počet registrovaných zdrojů, konflikty Resource ID, surplus/missing). |

---

## NGVA 1.0 XCDR2 datový model (per-node `IDL/` a `src/`)

Každý NGVA uzel v monorepu obsahuje **výhradně jím používané** XCDR2 `.idl` specifikace v `Decosis_<Uzel>/IDL/` (anotace `@appendable`, `@nested`, `@key`) a z nich přes CycloneDDS `idlc` vygenerované Python balíčky v `Decosis_<Uzel>/src/P_*/` spolu se sdíleným pomocníkem `ngva_xcdr2_common.py`:

| Uzel | Resource ID | XCDR2 moduly v `IDL/` |
| --- | :---: | --- |
| `Decosis_ROS2` | externí → proxy `3001` | *(žádné – běží mimo NGVA, komunikuje přes `DC5G` TCP `5000`)* |
| `Decosis_Registry` | `1001` | `LDM_Common`, `Vehicle_Configuration_PSM`, `Alarms_PSM` |
| `Decosis_gateway` | `2001` (+ proxy `3001`) | `LDM_Common`, `Vehicle_Configuration_PSM`, `Video_PSM`, `Alarms_PSM` |
| `Decosis_CID` | `2101` | `LDM_Common`, `Vehicle_Configuration_PSM`, `Video_PSM`, `VideoTracking_PSM`, `Tactical_Sensor_PSM`, `Navigation_Reference_PSM`, `Alarms_PSM` |
| `Decosis_HMI` | `1201` | `LDM_Common`, `Vehicle_Configuration_PSM`, `HMI_Presentation_PSM`, `Video_PSM`, `VideoTracking_PSM`, `Navigation_Reference_PSM` |
| `Decosis_HUMS` | `1101` | `LDM_Common`, `Vehicle_Configuration_PSM`, `Alarms_PSM`, `Video_PSM`, `VideoTracking_PSM`, `Tactical_Sensor_PSM`, `Navigation_Reference_PSM`, `HMI_Presentation_PSM` |

Přegenerování všech `Decosis_*/IDL/` a `Decosis_*/src/P_*` ze zdrojového repozitáře `IDL_FILES.git` (lokálně v ignorované složce `idl/`):

```bash
python scripts/convert_ngva_idl_xcdr2.py
```

---

## Spuštění přímo na Proxmox serveru

Na Proxmox hostiteli jsou skripty umístěny v adresáři `/root/5gddstestbed`:

**Správa LXC kontejnerů, konfigurace a izolace:**
- `./create_cluster.sh` – nastaví bridge `vmbr20` a NAT, vytvoří/spustí LXC kontejnery a připraví `inventory.ini`.
- `./test-connection-cluster.sh` – otestuje dostupnost všech uzlů přes Ansible (`ping`).
- `./update_cluster.sh` – spustí `site.yml` (síť, CycloneDDS, ROS 2 + Gazebo, Open5GS + UERANSIM + QoS, Prometheus + Grafana, `DDS_ISOLATION_GUARD`, `dds-discovery-exporter`, `Decosis_Registry`).
- `./set_isolation_mode.sh maintenance` / `strict` – přepnutí režimu firewallu `DDS_ISOLATION_GUARD` pro dočasné `apt-get` / `git pull` na kontejnerech.
- `./validate_integration.sh` – spustí integrační i izolační test (`validate_integration.yml`, všech 5 fází včetně negativního testu úniku RTPS na `vmbr0`).
- `./delete_cluster.sh` – zastaví a odstraní LXC kontejnery.

**Provozní spouštění a zastavování služeb:**
- `./start_cluster.sh` – nastartuje služby uvnitř běžících LXC kontejnerů.
- `./start_cluster_less_grafana.sh` – odlehčený start s nižší monitoring zátěží.
- `./stop_cluster.sh` – zastaví běžící procesy uvnitř clusteru (kontejnery nechá běžet).
- `./restart_cluster.sh` – restartuje LXC kontejnery a spustí služby.

**Pomocné skripty ve složce `scripts/`:**
- `scripts/convert_ngva_idl_xcdr2.py` – konverze NGVA 1.0 IDL → XCDR2 (`@appendable`, `@nested`, `@key`), synchronizace `ngva_xcdr2_common.py` a kompilace `idlc` do `Decosis_*/src/P_*`.
- `scripts/load_inventory.sh` – dynamicky načítá konfiguraci uzlů z `inventory.ini`.
- `scripts/start_5g_stack.sh` – spouští Open5GS Core a UERANSIM `nr-gnb` + `nr-ue` na 5G bráně.
- `scripts/generate_dashboards.py` – generuje Grafana dashboardy v `files/grafana_*_dashboard.json`.
- `scripts/extract_topics_meta.py` – pomocný extraktor metadat topiců.
- `scripts/dds_qos_auditor.py` – pasivní DDS QoS Compliance Auditor (`monitor-node`).
- `scripts/collect_run_bundle.py` – Out-of-Band sběrač výsledků běhu a kontrolních součtů pro Kadi4Mat (`01-bronze`).

### Rychlý postup na Proxmoxu (když už je cluster vytvořený)

```bash
cd /root/5gddstestbed
pct start 201 202 203 204 205  # pokud kontejnery neběží
./start_cluster.sh             # nebo ./start_cluster_less_grafana.sh
./validate_integration.sh      # ověření toku dat přes 5G bránu + izolace vmbr20
```

## Vzdálené spuštění z pracovního PC

Skripty čtou cílový server z `proxmox.host.ini`:
- `./start_proxmox_cluster.sh` – přes SSH nastartuje LXC kontejnery a spustí `/root/5gddstestbed/start_cluster.sh`.
- `./stop_proxmox_cluster.sh` – přes SSH zastaví služby a vypne LXC kontejnery.

## Ověření a unit testy (lokálně)

```powershell
python -m unittest discover -s Decosis_ROS2\tests -v
python -m unittest discover -s Decosis_gateway\tests -v
python -m unittest discover -s Decosis_CID\tests -v
python -m unittest discover -s Decosis_HUMS\tests -v
python -m unittest discover -s Decosis_HMI\tests -v
python -m unittest discover -s Decosis_Registry\tests -v
python -m unittest discover -s tests -v
```

## Přehled souborů a adresářů

- `proxmox.host.ini` – adresa a konfigurace vzdáleného Proxmox hostitele.
- `start_proxmox_cluster.sh`, `stop_proxmox_cluster.sh` – vzdálené spuštění/zastavení clusteru přes SSH.
- `create_cluster.sh`, `delete_cluster.sh`, `update_cluster.sh`, `set_isolation_mode.sh` – životní cyklus a izolace clusteru.
- `site.yml`, `inventory.ini`, `validate_integration.sh`, `validate_integration.yml` – Ansible konfigurace a 5fázová validace.
- `testbed.yml`, `ansible/` – deklarativní kontrakt a 5 vstupních playbooků (`provision`, `deploy`, `run_test`, `collect`, `teardown`) pro orchestrátor Vrstvy 2 (`SCTEST217`).
- `Decosis_ROS2/`, `Decosis_gateway/`, `Decosis_CID/`, `Decosis_HUMS/`, `Decosis_HMI/`, `Decosis_Registry/` – zdrojové kódy všech testovaných uzlů jako přímá součást monorepa `5Gtestbed` (`5gddstestbed.git`).
- `files/`, `scripts/`, `tests/` – exportery (`dds_discovery_exporter.py`, `dds_isolation_exporter.py`), `topics_meta.json`, firewall `DDS_ISOLATION_GUARD`, Grafana dashboardy, XCDR2 generátor a testy (včetně `test_ngva_xcdr2.py`).
- `idl/` – lokální externí zdroj `IDL_FILES.git` (ignorováno v `.gitignore`).
- `SCTEST217/` – oddělený repozitář platformy Vrstvy 2 (ignorováno v `.gitignore`).

## Požadavky

- Hostitel s **Proxmox VE** a nainstalovaným **Ansible**.
- LXC šablony na úložišti `local` (Debian 12 a Ubuntu 22.04) a úložiště `local-lvm`.
- Pro lokální přegenerování Python typů z IDL: `cyclonedds` (součástí je kompilátor `idlc`).
