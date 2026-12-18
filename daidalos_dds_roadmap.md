# Pracovní plán: Daidalos – Vendor-Agnostic DDS, OMG/RTPS testy a automatizovaný testbed

Tento plán propojuje stávající funkční základ (`5Gtestbed` + `Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID`, `Decosis_HUMS`, `Decosis_HMI`) s dalším rozvojem na infrastruktuře **Daidalos** (Dell PowerEdge R430 / Proxmox VE):
1. **Vendor-Agnostic DDS abstrakce** pro všechny uzly Decosis (Cyclone DDS, Fast DDS, RTI Connext, CoreDX).
2. **OMG / RTPS interoperabilitní a konformitní testy** (Shapes / OMG Interop Suite + křížová matice Decosis).
3. **Standalone „Kancelář vs. Továrna“ testbed** (GitLab CI/CD + sandboxy s `RUN_ID` + read-only DDS–Wazuh Bridge + archivace v Kadi4Mat).

---

## 1. Cílová architektura (Daidalos + Decosis)

```mermaid
flowchart LR
    subgraph Office["Kancelář (R430 #3 / Dev PC)"]
        AGY["Antigravity / VS Code + MCP"] --> GL["GitLab CE (IDL, QoS, IaC, MR)"]
    end

    subgraph Factory["Továrna (GitLab CI + Orchestrátor)"]
        GL --> CI["GitLab CI / LangGraph Runner"]
        CI -->|"Rollback snapshot / RUN_ID"| R430_1
        CI -->|"Sběr logů & metrik"| K4M["Kadi4Mat (Archiv běhů RUN_ID)"]
    end

    subgraph R430_1["R430 #1: Izolovaný DDS Sandbox (VLAN 20)"]
        GW["Decosis_gateway (Vendor A)"] <-->|"NGVA DDS (RTPS)"| CID["Decosis_CID (Vendor B)"]
        CID <-->|"NGVA / STANAG 4676"| HMI["Decosis_HMI (Vendor C)"]
        GW <--> HUMS["Decosis_HUMS (Vendor D)"]
        OMG["OMG RTPS / Shapes Sonda"] <-->|"RTPS Test"| GW
        MON["Pasivní RTPS sonda (tshark / Fast DDS Monitor)"] -.-> GW
    end

    subgraph R430_2["R430 #2: Security & Data (VLAN 10)"]
        BRIDGE["DDS-Wazuh Bridge (Read-Only)"] --> WAZUH["Wazuh SIEM (Manager + OpenSearch)"]
        WAZUH --> CI
    end

    R430_1 -.->|"Pasivní odposlech (DCPSParticipant, LDM, Security)"| BRIDGE
```

---

## 2. Konkrétní technické detaily

### 2.1 Vendor-Agnostic DDS vrstva (`decosis_dds_bus`)
Dnes si každý uzel (`Decosis_gateway/src/ngva_dds.py`, `Decosis_CID/src/ngva_stanag_dds.py`, `Decosis_HUMS/src/ngva_hums_dds.py`, `Decosis_HMI/src/ngva_hmi_dds.py`) definuje vlastní `IdlStruct` a přímá volání `cyclonedds`.

- **Kanonické OMG IDL kontrakty (`decosis_idl/`):**
  - `P_LDM_Common.idl`: `DecosisNodeStatus`, `DecosisAlarm`, `DecosisQoSCommand`.
  - `STANAG_4676.idl`: `TrackReport` (včetně podpory binárního pole / URI pro dokladové fotografie a KLV souřadnic).
  - Generování / mapování typů pro **XCDR1** i **XCDR2** (kritické pro interoperabilitu mezi Cyclone DDS, Fast DDS, RTI Connext a CoreDX).
- **Čisté Python rozhraní (`IDdsTransport`):**
  - `connect(domain_id: int, peers: list[str], qos_profile: str)`
  - `publish(topic: str, sample: dataclass)`
  - `subscribe(topic: str, msg_type: type, handler: Callable)` (interně řeší `KeepLast(32)` a filtraci neplatných vzorků)
  - `subscribe_builtin_participants(handler)` (pro `DDS-Wazuh Bridge` a `HUMS`)
  - **Oddělení PLEVID:** Přenos videa + KLV (`Decosis_gateway` → `Decosis_CID` přes UDP GVSP) zůstává zcela mimo DDS sběrnici.
- **Konkrétní vendor adaptéry (pluginy přes `DECOSIS_DDS_VENDOR`):**
  1. `CycloneDdsAdapter` (`cyclonedds` Python SDK, výchozí).
  2. `FastDdsAdapter` (`eprosima-fastdds` Python binding + `FASTDDS_DEFAULT_PROFILES_FILE` XML pro unicast `initialPeersList` a vypnutý multicast).
  3. `ConnextDdsAdapter` (`rti.connextdds` Python API + `NDDS_QOS_PROFILES.xml` s `UDPv4` unicast peers).
  4. `CoreDxDdsAdapter` (Twin Oaks CoreDX Python/C-wrapper přes `ctypes`/`pybind11`).
  5. `InMemoryMockAdapter` (jednotný mock pro deterministické unit testy bez sítě).

### 2.2 OMG / RTPS testy a Cross-Vendor Compatibility Matrix
- **Vrstva 1 – Referenční OMG / RTPS testy:**
  - Integrace **eProsima Shapes Demo (CLI/headless)** a **OpenDDS `ishapes`** / vybraných testů z **OMG DDS Interoperability Test Suite** do sandboxu na `vmbr20`.
  - Testované scénáře: `Square/Circle/Triangle` přes 5G bránu (`5QI 82` URLLC vs. `5QI 9` Best Effort), `RELIABLE` vs `BEST_EFFORT`, `TRANSIENT_LOCAL` durability, `DEADLINE`, `LIVELINESS`, `OWNERSHIP`, `XCDR1` vs `XCDR2`.
- **Vrstva 2 – Křížové Decosis testy:**
  - Automatizovaná exekuce matice kombinací `Gateway × CID × HMI × HUMS` napříč všemi dostupnými vendory (např. `Gateway[Cyclone] ↔ CID[FastDDS] ↔ HMI[Connext] ↔ HUMS[CoreDX]`).
  - Ověřované invarianty v každé kombinaci:
    - Discovery & 1 Hz `NodeStatus` heartbeat v `HUMS`,
    - `QoSCommand` (`THROTTLE` 0.25 Hz / `RESUME`),
    - `STANAG4676/TrackReport` doručení do `Decosis_HMI` včetně KLV souřadnic a dokladových snímků,
    - `DDS_ISOLATION_GUARD`: kontrola přes `tshark` / `dds_isolation_exporter`, že `dds_external_rtps_observed_total == 0`.

### 2.3 Daidalos infrastruktura, Sandboxing, Wazuh & Kadi4Mat
- **Sandboxing a `RUN_ID`:**
  - Každý testovací běh má unikátní `RUN_ID` (např. `20261220_cyclone_fastdds_5qi82_<git_sha>`).
  - Rychlé testy: izolované Docker Compose projekty (`DDS_DOMAIN_ID` + `internal: true`).
  - Tvrdé testy: Proxmox snapshot rollback na R430 #1 + `tc netem` profily.
- **Read-Only DDS–Wazuh Bridge:**
  - Implementován přímo nad `IDdsTransport` (takže funguje nezávisle na tom, jakým DDS vendorem běží testované uzly!).
  - Do každého JSON logu přidává `run_id`, sleduje `PARTICIPANT_JOINED/REMOVED`, `LIVELINESS_LOST`, `NGVA_ALARM` a `AUTH_FAILURE` (při zapnutém DDS-Security).
- **Archivace v Kadi4Mat:**
  - Po doběhu matice CI/orchestrátor stáhne alerty z Wazuhu (filtrované podle `run_id`), metriky latence/ztrátovosti z Promethea/evaluátoru a PCAP výřezy, a uloží je přes REST API do Kadi4Mat jako srovnatelný záznam.

---

## 3. Časový harmonogram po týdnech (10 týdnů)

| Týden | Fáze | Konkrétní úkoly a deliverables | Ověřovací brána (Gate) |
| :---: | --- | --- | --- |
| **T1** | **Kanonické IDL & API návrh** | Sjednocení `P_LDM_Common.idl` a `STANAG_4676.idl`; návrh balíčku `decosis_dds_bus` (`IDdsTransport`, `InMemoryMockAdapter`). | Unit testy kontraktů zelené; schválený MR v GitLabu. |
| **T2** | **CycloneDDS adaptér & refaktor** | Implementace `CycloneDdsAdapter`; přepojení `Decosis_gateway`, `Decosis_CID`, `Decosis_HUMS`, `Decosis_HMI` na `decosis_dds_bus`. | Všechny stávající unit testy + `./validate_integration.sh` (5 fází) na Proxmoxu 100% zelené. |
| **T3** | **Fast DDS adaptér** | Implementace `FastDdsAdapter` + XML profily (unicast peers, multicast OFF) v `site.yml` / kontejnerech. | První cross-vendor běh: `Decosis_gateway` (Cyclone) ↔ `Decosis_CID` (Fast DDS) v `5Gtestbed`. |
| **T4** | **RTI Connext & CoreDX adaptéry** | Implementace `ConnextDdsAdapter` a `CoreDxDdsAdapter` (příp. licenční/SDK kontejnery na R430). Řešení XCDR1/XCDR2 kompatibility. | Každý ze 4 vendorů projde loopback a 2-uzlovým smoke testem. |
| **T5** | **OMG / RTPS & Shapes testy** | Integrace headless Shapes / OMG Interop Test Suite na `dds-node` a `ros2-node`; napojení na `5QI 82` / `5QI 9` QoS profily a `tshark` RTPS inspekci. | Automatizovaný report OMG RTPS testů + `0` RTPS úniků na `vmbr0`. |
| **T6** | **Cross-Vendor Compatibility Matrix** | Skript/pipeline pro automatické spouštění matice kombinací vendorů (`4 × 4` páry + QoS matching + `THROTTLE`/`RESUME` + výpadek uzlu). | Vygenerovaná matice kompatibility (latence, ztrátovost, QoS shoda) v JSON/HTML. |
| **T7** | **Daidalos R430 IaC & GitLab** | Terraform + Ansible bootstrap na Dell PowerEdge R430 (VLAN 10 Mgmt, VLAN 20 Isolated DDS); nasazení GitLab CE + Runnerů + snapshot šablony. | Funkční `terraform apply`, čistý rollback snapshotu, běžící CI pipeline. |
| **T8** | **DDS–Wazuh Bridge (Read-Only)** | Napojení `decosis_dds_bus` na `DDS-Wazuh Bridge`; nasazení Wazuh Stacku na R430 #2, XML pravidla a `RUN_ID` korelace. | Výpadek testovacího DDS uzlu vyvolá do 5 s alert `PARTICIPANT_REMOVED` s `run_id` ve Wazuhu. |
| **T9** | **Kadi4Mat & Sandbox Orchestrátor** | Napojení Kadi4Mat REST API; automatický export PCAP + Wazuh alertů + Prometheus metrik do Kadi4Mat; nastavení MCP pro Antigravity. | Změna IDL nebo QoS v GitLabu automaticky spustí sandbox matici a uloží srovnání do Kadi4Mat. |
| **T10** | **Stabilizace & Publikační výstup** | 24h zátěžový běh vybraných kombinací vendorů, vyhodnocení dat v Kadi4Mat, příprava podkladů pro článek (Sensors / IEEE Access / ICMCIS) a aktualizace `.agent/`. | Úspěšný 24h běh bez OOM/výpadků, kompletní srovnávací dataset pro publikaci. |

---

## 4. Ochrana architektury při rozvoji (`.agent/`)
- Každý nový adaptér i OMG/RTPS test musí respektovat invarianty v `AGENTS.md` a `.agent/rules/02-dds-isolation-and-security.md` (`AllowMulticast=false`, unicast `<Peers>`, `DDS_ISOLATION_GUARD` `strict`, vypnutý `apt-daily*` v kontejnerech).
- Pro `decosis_dds_bus` založit vlastní repozitář a v `.agent/skills/extend-architecture/SKILL.md` doplnit checklist pro přidání nového DDS vendor adaptéru.
