# AGENTS.md – 5G DDS Testbed & Decosis

Tento soubor definuje nepřekročitelné invarianty projektu `5Gtestbed` a navázaného systému `Decosis`.

## Nepřekročitelné invarianty

1. **Izolace DDS sběrnice (nulový únik na `vmbr0`):**
   - Na všech uzlech musí být v `/etc/cyclonedds.xml` nastaveno `<AllowMulticast>false</AllowMulticast>` a pouze interní `<Peers>` (`192.168.20.x`).
   - Hostitelský firewall `DDS_ISOLATION_GUARD` (`dds-isolation-firewall.service`, `Before=pve-container@.service`) a exporter `dds-isolation-guard.service` (`192.168.20.1:9105`) musí zůstat aktivní; `dds_external_rtps_observed_total` musí být vždy `0`.
   - Pro dočasné `apt-get` / `git` na kontejnerech použij `./set_isolation_mode.sh maintenance` a po dokončení vrať `./set_isolation_mode.sh strict`.

2. **CycloneDDS Python pravidla:**
   - V modulech definujících `IdlStruct` **nikdy nepoužívej** `from __future__ import annotations` (způsobuje `TypeError` při rozlišení typů v `cyclonedds`).
   - Každý `DataReader` musí mít `Qos(Policy.History.KeepLast(32))`, číst přes `take(N=64)` a filtrovat `InvalidSample` (přes `isinstance(s, ExpectedClass)` nebo `hasattr(...)`).

3. **Jednotné monorepo `5gddstestbed` + `Decosis_*` a kontrakt `testbed.yml`:**
   - Složky `Decosis_ROS2/`, `Decosis_gateway/`, `Decosis_CID/`, `Decosis_HUMS/`, `Decosis_HMI/` a `Decosis_Registry/` jsou **přímou součástí monorepa `5Gtestbed`** (`5gddstestbed.git`), takže jeden commit SHA jednoznačně určuje verzi testovací stolice i všech testovaných uzlů.
   - Deklarativním kontraktem vůči orchestrátoru Vrstvy 2 (`SCTEST217`) je soubor `testbed.yml` + 5 Ansible playbooků (`ansible/{provision,deploy,run_test,collect,teardown}.yml`).
   - Pouze složka `SCTEST217/` (platforma Vrstvy 2) zůstává samostatným git repozitářem ignorovaným v `5Gtestbed/.gitignore`.

4. **Prometheus & Grafana pravidla:**
   - Nikdy nepoužívej proměnlivé hodnoty (např. `state="ONLINE"`) jako Prometheus label na gauge metrice.
   - V `files/prometheus_full.yml` používej `honor_labels: true` pro exportery s vlastním labelem `node`.
   - Dashboardy vždy generuj přes `python scripts/generate_dashboards.py` a v PromQL používej `max(...)`.

5. **Povinná ověřovací brána před dokončením změn:**
   - Unit testy upravených `Decosis_*` komponent (`python -m unittest discover -s <repo>/tests -v`).
   - Syntaxe Ansible (`ansible-playbook -i inventory.ini site.yml --syntax-check`).
   - Integrační a izolační test (`./validate_integration.sh` – všech 5 fází včetně Fáze 5 izolace).

6. **Zákaz přímých úprav na serverech (pouze Git workflow):**
   - Veškeré úpravy kódu a konfigurace se provádějí **výhradně lokálně** v příslušném repozitáři.
   - Změny se vždy **commitnou a pushnou** z lokálního repozitáře do vzdáleného repozitáře (GitHub / Forgejo).
   - Na cílových serverech a kontejnerech se nasazuje **pouze přes `git pull`** (přímé úpravy souborů na serveru nejsou povoleny).

## Detailní pravidla a postupy
- Architektonická pravidla: `.agent/rules/`
- Provozní runbooky (skills): `.agent/skills/`
