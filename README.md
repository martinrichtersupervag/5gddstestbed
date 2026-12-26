# 5G DDS Testbed

Sada Bash a Ansible skriptů pro automatické vytvoření, konfiguraci, otestování a smazání testovacího clusteru na **Proxmox VE**. Cluster slouží k simulaci a měření toku dat (DDS / ROS 2 telemetrie) přes privátní 5G síť s řízením kvality služby (QoS).

## Co cluster obsahuje

Skripty na Proxmoxu vytvoří izolovanou síť (`vmbr20`, `192.168.20.0/24`) s přístupem k internetu přes NAT a 4 LXC kontejnery:

| CT ID | Hostname | IP adresa | OS | Role |
| :---: | --- | --- | --- | --- |
| `201` | `dds-node` | `192.168.20.11` | Debian 12 | **DDS uzel** – CycloneDDS, generátor/klient telemetrických dat. |
| `202` | `ros2-node` | `192.168.20.12` | Ubuntu 22.04 | **ROS 2 / Gazebo uzel** – ROS 2 Humble, Gazebo Garden, PX4/mmWave workspace, přijímač a validátor dat. |
| `203` | `gateway-node` | `192.168.20.13` | Ubuntu 22.04 | **5G Gateway** – Open5GS (5G Core) + UERANSIM (gNB/UE), směrování provozu a emulace QoS (`tc netem`: profily 5QI 82 URLLC a 5QI 9 Best Effort). |
| `204` | `monitor-node` | `192.168.20.14` | Debian 12 | **Monitoring & HMI** – Prometheus, Grafana, `Decosis_CID`, `Decosis_HUMS` (`:8080`) a `Decosis_HMI` (`:8090`, taktické HMI pro obsluhu vozidla). |

Veškerý provoz mezi `dds-node` a `ros2-node` je směrován přes `gateway-node`, kde prochází simulovanou 5G sítí a QoS pravidly.

### Decosis uzly a porty (DNAT přes Proxmox hostitele)
- **Grafana:** `:3000` (`monitor-node`)
- **Decosis HUMS:** `:8080` (`monitor-node`, technický dohled uzlů, QoS a alertů)
- **Decosis HMI:** `:8090` (`monitor-node`, taktický přehled detekcí `STANAG4676/Decosis/TrackReport` a GPS KLV pro obsluhu vozidla)
- **Prometheus:** `:9090` (`monitor-node`)
- **Testbed Evaluator Metrics:** `:9101` (`ros2-node`)

## Spuštění přímo na Proxmox serveru

Na Proxmox hostiteli (`192.168.0.233`) jsou skripty umístěny v adresáři:

```bash
cd /root/5gddstestbed
```

### Přehled skriptů v `/root/5gddstestbed`

**Správa LXC kontejnerů a konfigurace (Ansible):**
- `./create_cluster.sh` – nastaví síťový bridge `vmbr20` a NAT, vygeneruje/načte SSH klíče, vytvoří a spustí kontejnery `201–204` a připraví `inventory.ini`.
- `./test-connection-cluster.sh` – otestuje dostupnost všech uzlů přes Ansible (`ping`).
- `./update_cluster.sh` – spustí hlavní Ansible playbook `site.yml` pro instalaci a konfiguraci software na všech 4 uzlech (síť, CycloneDDS, ROS 2 + Gazebo, Open5GS + UERANSIM + QoS, Prometheus + Grafana).
- `./validate_integration.sh` – spustí integrační test (`validate_integration.yml`): zkontroluje 5G bránu, odešle testovací dávku DDS zpráv z `dds-node` na `ros2-node` a vypíše výsledky (ztrátovost a latenci oproti SLA) do konzole.
- `./delete_cluster.sh` – zastaví a kompletně odstraní kontejnery `201–204` (`pct destroy --purge`).

**Provozní spouštění a zastavování služeb v clusteru:**
- `./start_cluster.sh` – nastartuje všechny služby a procesy uvnitř běžících LXC kontejnerů (bez jejich rebootu).
- `./start_cluster_less_grafana.sh` – odlehčený start bez zbytečné monitoring zátěže (Grafana/Prometheus jen pro základní přehled, `prometheus-node-exporter` běží pouze na `ros2-node`, bez exporterů na `dds-node` a `gateway-node` a bez ping smyček `testbed-metrics-exporter`).
- `./stop_cluster.sh` – zastaví běžící procesy a síťový provoz uvnitř clusteru, ale LXC kontejnery nechá běžet.
- `./restart_cluster.sh` – restartuje všechny LXC kontejnery a následně spustí všechny služby.

**Pomocné skripty ve složce `scripts/`:**
- `scripts/load_inventory.sh` – dynamicky načítá konfiguraci uzlů z `inventory.ini` pro ostatní bash skripty.
- `scripts/start_5g_stack.sh` – spouští Open5GS Core démony a UERANSIM `nr-gnb` + `nr-ue` na 5G bráně.
- `scripts/generate_dashboards.py` – vygeneruje všechny Grafana dashboardy v `files/grafana_*_dashboard.json` (přehledové i per-node).
- `scripts/extract_topics_meta.py` – generuje `files/topics_meta.json` z Python `IdlStruct` definic Decosis uzlů.
- `scripts/dds_qos_auditor.py` – pasivní DDS QoS Compliance Auditor (nasazován na `monitor-node`).
- `scripts/collect_run_bundle.py` – Out-of-Band sběrač výsledků běhu a kontrolních součtů pro Kadi4Mat (`01-bronze`).

### Rychlý postup na Proxmoxu (když už je cluster vytvořený)

```bash
cd /root/5gddstestbed
pct start 201 202 203 204      # pokud kontejnery neběží
./start_cluster.sh             # nebo ./start_cluster_less_grafana.sh
./validate_integration.sh      # ověření toku dat přes 5G bránu
```

## Vzdálené spuštění z pracovního PC

Pro spuštění nebo zastavení celého clusteru (kontejnerů i služeb) ze vzdáleného počítače přes SSH slouží skripty v tomto repozitáři, které čtou cílový server z `proxmox.host.ini` (`proxmox_host=192.168.0.233`):

- `./start_proxmox_cluster.sh` – přes SSH nastartuje LXC kontejnery `201–204` a spustí `/root/5gddstestbed/start_cluster.sh`.
- `./stop_proxmox_cluster.sh` – přes SSH spustí `/root/5gddstestbed/stop_cluster.sh` a poté vypne kontejnery `201–204`.

## Přehled souborů

- `proxmox.host.ini` – adresa a konfigurace vzdáleného Proxmox hostitele (`proxmox_host`, `proxmox_user`, `remote_dir`, `ct_ids`).
- `start_proxmox_cluster.sh`, `stop_proxmox_cluster.sh` – vzdálené spuštění a zastavení celého clusteru (LXC kontejnerů i služeb) přes SSH dle `proxmox.host.ini`.
- `create_cluster.sh`, `delete_cluster.sh` – vytvoření a smazání LXC kontejnerů v Proxmoxu.
- `update_cluster.sh`, `site.yml`, `inventory.ini` – instalace a konfigurace všech uzlů pomocí Ansible.
- `test-connection-cluster.sh` – rychlá kontrola SSH/Ansible konektivity.
- `validate_integration.sh`, `validate_integration.yml` – automatizovaný test přenosu dat a SLA.
- `testbed.yml`, `ansible/` – deklarativní kontrakt a 5 vstupních playbooků (`provision`, `deploy`, `run_test`, `collect`, `teardown`) pro orchestrátor Vrstvy 2 (`SCTEST217`).
- `Decosis_ROS2/`, `Decosis_gateway/`, `Decosis_CID/`, `Decosis_HUMS/`, `Decosis_HMI/`, `Decosis_Registry/` – zdrojové kódy všech testovaných uzlů jako přímá součást monorepa `5Gtestbed`.
- `files/`, `scripts/`, `tests/` – exportery, firewall `DDS_ISOLATION_GUARD`, Prometheus konfigurace, Grafana dashboardy, compliance nástroje a unit testy.
- `SCTEST217/` – oddělený repozitář platformy Vrstvy 2 (ignorován v `.gitignore`). Výsledky simulací a Jupyter notebooky se ukládají do **Kadi4Mat** / **Forgejo + JupyterLab** (nikoli do tohoto repozitáře).

## Požadavky

- Hostitel s **Proxmox VE** a nainstalovaným **Ansible**.
- Stažené LXC šablony na úložišti `local` (Debian 12 a Ubuntu 22.04) a dostupné úložiště `local-lvm` (lze upravit v `create_cluster.sh`).
