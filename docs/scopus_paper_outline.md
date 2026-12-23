# Osnova konferenčního článku (ICMT Brno / IEEE Xplore / Scopus): Modulární 5G/DDS Testbed, NGVA adaptace a FAIR orchestrace měření

> [!NOTE]
> **Cílová konference:** *ICMT – International Conference on Military Technologies (Brno, IEEE Xplore / Scopus)*.
> **Bezpečnostní a publikační rámec:** Článek vychází **výhradně z otevřených, veřejně dostupných specifikací a open-source komponent** (veřejné specifikace OMG DDS / DDSI-RTPS, veřejně publikované části NATO STANAG 4754 / AEP-4754 Land Data Model, otevřené principy STANAG 4676, MISB KLV, GigE Vision / PLEVID, 3GPP TS 23.501 a FAIR RDM / Kadi4Mat / RO-Crate). Neobsahuje žádné utajované ani omezené podklady. Téma **ISO 23247 Digital Shadow / Digital Twin** je záměrně ponecháno pro samostatný navazující článek (zde zmíněno pouze jednou větou ve *Future Work*).

---

## Návrhy názvu článku (English / Czech)

1. **Varianta A (doporučená pro ICMT Brno – spojení NGVA, 5G/DDS a reprodukovatelného compliance testování):**
   - **EN:** *A Reproducible Isolated 5G and OMG DDS Testbed for QoS Compliance Verification of NATO Generic Vehicle Architecture (NGVA) Subsystems*
   - **CZ:** *Reprodukovatelný izolovaný 5G a OMG DDS testbed pro ověřování QoS shody subsystémů vozidlové architektury NATO NGVA*
2. **Varianta B (důraz na heterogenní taktické spoje, HUMS/HMI a Kadi4Mat archivaci):**
   - **EN:** *Automated QoS Evaluation and FAIR Archiving of NGVA AEP-4754 and STANAG 4676 Data Flows over Emulated 5G Tactical Links*
3. **Varianta C (důraz na architekturu testbedu a Zero-Leak izolaci):**
   - **EN:** *Design of an Ephemeral Zero-Leak DDS Testbed for Multi-Scenario Verification of Tactical Vehicle Middleware over 5G Networks*

**Keywords:** `OMG DDS`, `DDSI-RTPS`, `NATO Generic Vehicle Architecture (NGVA)`, `AEP-4754 / STANAG 4754`, `STANAG 4676`, `HUMS`, `5G QoS (5QI)`, `Zero-Leak Network Isolation`, `FAIR Research Data Management`, `Kadi4Mat`, `RO-Crate`

---

## Přehled veřejných standardů a principů použitých v článku

| Vrstva systému | Veřejný standard / specifikace | Konkrétní implementace v testbedu |
| :--- | :--- | :--- |
| **Middleware & datová sběrnice** | **OMG DDS v1.4**, **OMG DDSI-RTPS v2.5** | Eclipse CycloneDDS (architektura připravena i pro FastDDS, RTI Connext, CoreDX); striktní unicast discovery (`AllowMulticast=false`); pasivní audit built-in DCPS topiků (`DCPSParticipant`, `DCPSPublication`, `DCPSSubscription`); ověřování `Reliability`, `Durability` a `History.KeepLast(32)`. |
| **Vozidlová architektura** | **Veřejný datový model NATO NGVA (AEP-4754 / STANAG 4754 LDM)** | 17 veřejných LDM IDL doménových modulů (`LDM_Common_1.0`, `Alarms_1.0`, `Video_1.0`, `Video_Tracking_1.0`, `HMI_Presentation_1.0`, `HMI_Input_Devices_1.0`, `Navigation_Reference_1.0`, `Tactical_Sensor_1.0`, `Power_1.0` aj.); implementace technického dohledu `Decosis_HUMS` (`:8080`) a taktického displeje `Decosis_HMI` (`:8090`). |
| **Video & situační přehled** | **Veřejné principy STANAG 4676**, **PLEVID / GigE Vision (GVSP)**, **MISB KLV** | Přenos obrazových rámců s KLV GPS metadaty z externího senzoru (`Decosis_ROS2`) přes 5G bránu, převod na vozidlový stream PLEVID/GVSP (`Decosis_gateway`), detekce objektů (`Decosis_CID`) a publikace tracků `STANAG4676/Decosis/TrackReport`. |
| **Bezdrátový a síťový transport** | **3GPP TS 23.501 (5G QoS – 5QI profily)** | Privátní 5G Core & RAN (`Open5GS` + `UERANSIM`) a linková emulace (`tc netem`) pro srovnání **5QI 82** (URLLC / nízká latence) vs. **5QI 9** (Best Effort / zvýšený jitter a ztrátovost); modulární podpora i dalších rozhraní (Ethernet L2, NAT router, Wi-Fi, reálný 5G modem). |
| **Izolace laboratorní sítě** | **Zero-Leak RTPS Containment** | `DDS_ISOLATION_GUARD`: unicast konfigurace + hostitelský bridge firewall (`strict` / `maintenance`) + kontinuální sniffer vnějšího rozhraní (`dds_external_rtps_observed_total == 0`) + vyčítání metrik přes read-only SSH loopback tunel. |
| **Správa experimentálních dat** | **FAIR Principles**, **RO-Crate 1.1 (JSON-LD)** | Orchestrátor **SCTEST217** + **Kadi4Mat** (`01-bronze` surová data, PCAP, `source_snapshot.tar.gz`, `SHA256SUMS.txt`, `ro-crate-metadata.json` → `02-silver` automatický anglický compliance report s vazbou `is_derived_from` → `03-gold` + lokální Zenodo DOI sandbox). |

---

## Struktura článku po kapitolách (IEEE 2-sloupcový formát ICMT, 6–8 stran)

### Abstract (~150–180 slov)
- **Kontext:** Moderní vojenské i civilní robotické platformy integrují interní datové sběrnice založené na standardu **OMG DDS** (např. vozidlová architektura **NATO NGVA / AEP-4754**) s externími bezdrátovými senzory (UGV/UAV) připojenými přes privátní **5G** sítě či jiná taktická rozhraní.
- **Problém:** Ověřování shody (compliance) QoS parametrů v laboratorních podmínkách naráží na úniky RTPS provozu do okolní sítě, obtížnou opakovatelnost při přestavbě testbedu a chybějící vazbu mezi surovými naměřenými daty, přesnou verzí zdrojového kódu a síťovou konfigurací.
- **Řešení:** Článek představuje modulární **5G/DDS Testbed** s referenčním NGVA subsystémem **Decosis** (zahrnujícím HUMS, taktické HMI, video bránu PLEVID/GVSP a detektor cílů) řízený nadřazeným orchestrátorem **SCTEST217** s archivací do systému **Kadi4Mat**.
- **Výsledky:** Vícehodinové srovnávací kampaně (3 h / 10 800 s na běh) kvantifikují souhru 5G profilů (**5QI 82** vs. **5QI 9**) a DDS QoS politik (**RELIABLE/TRANSIENT_LOCAL** vs. **BEST_EFFORT/VOLATILE**), potvrzují nulový únik RTPS paketů mimo testbed (`0` leaks) a plně automatizovanou reprodukovatelnost měření.

---

### I. Introduction (cca 1 strana)
1. **Provozní motivace:**
   - Propojování osádkových vozidel (implementujících otevřené principy **NGVA / AEP-4754**) s bezosádkovými prostředky (ROS 2 UGV/UAV) přes mobilní sítě 5G, Wi-Fi nebo taktické IP routery.
   - Zásadní vliv souhry **transportního QoS (5G 5QI)** a **aplikačního middleware QoS (OMG DDS Reliability, Durability, History)** na latenci, jitter a ztrátovost telemetrie i videa.
   - Praktický problém výzkumných pracovišť: testovací sestavy se často mění, spouštějí na různém hardwaru (malé laboratorní PC, ARM SBC, rackové servery) a přestavují — bez systematické orchestrace a datového archivu nelze zpětně doložit podmínky měření.
2. **Hlavní přínosy článku (Contributions):**
   - **Podpůrná orchestrační a archivační architektura (`SCTEST217` + `Kadi4Mat`):** Webově řízený orchestrátor zajišťující preflight kontrolu kapacity (RAM, disk, max. doba běhu), FIFO plánování kampaní, automatický deployment z lokálního Git serveru (**Forgejo**), průběžný sběr metrik (**Prometheus/Grafana**) a neměnnou archivaci surových dat i zdrojového snapshotu v **Kadi4Mat** (RO-Crate 1.1).
   - **Izolovaný 5G/DDS Testbed s nulovým únikem (`DDS_ISOLATION_GUARD`):** Efemérní 4uzlová architektura kombinující DDS unicast, kernelový firewall a pasivní RTPS sniffer s matematicky i provozně vynuceným invariantem `0` uniklých RTPS paketů do LAN.
   - **NGVA / STANAG 4676 adaptace (`Decosis`):** Experimentální ověření veřejných NGVA LDM IDL modulů, oddělení video toku (PLEVID/GVSP + KLV) od DDS řízení/diagnostiky a implementace uzavřené vazby mezi `Decosis_HUMS` (aktivní řízení QoS `THROTTLE`/`RESUME`, NGVA alarmy) a `Decosis_HMI`.
   - **Dlouhodobé (3h+) srovnávací vyhodnocení QoS:** Experimentální matice kombinující 5G profily (`5QI 82` vs. `5QI 9`) a DDS politiky (`RELIABLE` vs. `BEST_EFFORT`).

---

### II. Background and Open Standards (cca 0.75–1 strana)
- **OMG DDS & DDSI-RTPS v taktických a robotických systémech:** Význam QoS kontraktů (RxO – *Requested vs. Offered*) a pasivní inspekce přes vestavěné DCPS discovery topiky.
- **Veřejný rámec NATO NGVA (AEP-4754) a STANAG 4676:** Architektonické rozdělení na:
  1. strukturovaná stavová, řídicí a poplašná data na DDS sběrnici (Land Data Model – LDM),
  2. nízkolatenční proudové video s metadaty (PLEVID / GigE Vision GVSP + MISB KLV),
  3. taktické sledování objektů (STANAG 4676 Track Reports) a diagnostiku vozidla (HUMS).
- **FAIR správa experimentálních dat v inženýrském výzkumu:** Využití systému **Kadi4Mat** a standardu **RO-Crate 1.1** pro uchování surových důkazů měření (*Bronze*) a automatizovaných protokolů shody (*Silver*).

---

### III. Supporting Orchestration and Archiving Architecture: SCTEST217 & Kadi4Mat (cca 1.5 strany)

```mermaid
flowchart TB
    subgraph CoreHub ["Permanent Supporting Core - SCTEST217"]
        Git["CT 314: Forgejo Git (:3000) - Scenario Branches & Testbed Code"]
        Orch["CT 312: SCTEST217 Orchestrator (:8501) - Preflight, FIFO Queue & Ansible"]
        Prom["CT 313: Prometheus (:9090) & Grafana (:3000) - Persistent Metrics by run_id"]
        Kadi["CT 311: Kadi4Mat (:80) & Zenodo Sandbox (:8095) - 01-Bronze / 02-Silver"]
        Git -->|"git clone + source_snapshot.tar.gz"| Orch
        Orch -->|"SSH loopback tunnel + file_sd"| Prom
        Orch -->|"RO-Crate 1.1 + PCAP + Audit JSONL"| Kadi
    end

    subgraph Targets ["Heterogeneous Registered Compute Targets (/config & /targets)"]
        PVE["Proxmox VE Hosts (8 GB Lab Nodes / 64 GB Dell R430)"]
        SBC["Physical Edge Nodes (ARM SBC / Routers / Real 5G Modems)"]
    end

    Orch -->|"5-Phase Ansible Contract (provision -> teardown)"| PVE
    Orch -->|"SSH Ed25519 Bootstrap & Role Mapping"| SBC
```

- **3.1 Cíle podpůrné architektury:**
  - Zachování kompletní historie a surových dat i při opakovaném smazání a znovuvytvoření celého testbedu.
  - Podpora více nezávislých projektů a hardwarových lokalit (abstrakce fyzického zapojení v `/config`: Ethernet L2, router s NATem, Wi-Fi, emulovaný či reálný 5G modem; správa a SSH inicializace strojů v `/targets`).
- **3.2 Univerzální 5fázový kontrakt (`testbed.yml`) a kapacitní Preflight:**
  - Každý připojený testbed implementuje jednotné rozhraní 5 Ansible playbooků: `provision.yml` → `deploy.yml` → `run_test.yml` → `collect.yml` → `teardown.yml` (s politikami `destroy_nodes`, `stop_services`, `keep_running`).
  - **Preflight kontrola kapacity:** Před zařazením běhu do FIFO fronty orchestrátor zkontroluje RAM cílových hostitelů a volné místo na disku pro zvolený režim záznamu PCAP (`headers_only` se `snaplen=256` a BPF filtrem vs. `full_with_video`) a vypočte maximální bezpečnou dobu testu $T_{\max}$.
  - **Přesné měření času:** Režie výstavby a konfigurace kontejnerů je oddělena od vlastního měřeného okna `RUNNING`; synchronizace hodin hostitele je ověřována přes `chrony` NTP (`time_sync_offset_ms`).
- **3.3 Medailonová archivace v Kadi4Mat (`01-bronze` / `02-silver`):**
  - **`01-bronze` (surový neměnný důkaz):** `traffic.pcap`, `telemetry_raw.jsonl`, `dds_qos_audit.jsonl`, `isolation_audit.json`, `run_manifest.json`, kompletní logy Ansible, archiv přesně spuštěného kódu `source_snapshot.tar.gz`, kryptografické otisky `SHA256SUMS.txt` a graf `ro-crate-metadata.json`.
  - **`02-silver` (automatizovaná analýza):** Compliance Evaluator automaticky vyhodnotí izolaci sběrnice, shodu DDS QoS a SLA telemetrii, vygeneruje anglický `compliance_report.json` + `.html` a v Kadi4Mat jej propojí se surovým měřením vazbou `is_derived_from`.
  - **Centralizovaná observabilita (`CT 313`):** Prometheus a 15panelový Grafana dashboard zůstávají trvale mimo efemérní testbed, takže průběhy CPU, RAM, síťového toku i objevené DDS endpointy lze analyzovat podle `run_id` i po smazání měřených uzlů.

---

### IV. The 5Gtestbed Architecture, Link Emulation, and Zero-Leak Isolation (cca 1.25 strany)
- **4.1 Topologie 4uzlového testovacího slotu (`192.168.<20+k>.0/24`):**
  - `dds-node` (`.11` – vysílač / vozidlová brána), `ros2-node` (`.12` – ROS 2 / senzorový uzel a validátor), `gateway-node` (`.13` – 5G brána), `monitor-node` (`.14` – pasivní QoS auditor, discovery exporter, CID, HUMS, HMI).
- **4.2 Emulace 5G modemu a heterogenních přenosových rozhraní:**
  - Integrace privátního 5G jádra a rádiové sítě (`Open5GS` SMF/UPF + `UERANSIM` gNB/UE) a deterministického řízení linkových parametrů (`tc netem` na `gateway-node` s potlačením ICMP redirectů, aby 100 % provozu procházelo bránou).
  - Parametrizace 3GPP profilů: **5QI 82** (URLLC / taktické řízení: nízké zpoždění `2 ms ± 0.5 ms`, `0 %` ztráta, `50 Mbit/s`) vs. **5QI 9** (Best Effort / degradovaný spoj: `25 ms ± 10 ms`, `1 %` paketová ztráta, `10 Mbit/s`).
  - Rozšiřitelnost na další rozhraní (reálný 5G modem, Wi-Fi, OpenWrt router, externí HW uzly).
- **4.3 Izolační obal `DDS_ISOLATION_GUARD` a pasivní DCPS QoS audit:**
  - Tříúrovňová ochrana proti úniku RTPS paketů mimo vyhrazený bridge `vmbr2<k>` + bezpečný sběr metrik přes dočasný SSH loopback tunel bez otevírání portů na `vmbr0`.
  - Neinvazivní `dds_qos_auditor.py` a `dds_discovery_exporter.py` čtoucí přímo DDS DCPS built-in topiky.

---

### V. NGVA (AEP-4754) Adaptation: HMI, HUMS, IDL Data Model, and Video Pipeline (cca 1.5 strany)

```mermaid
sequenceDiagram
    participant ROS2 as "Decosis_ROS2 (ros2-node .12)"
    participant GW5G as "5G Modem / Gateway (gateway-node .13)"
    participant DGW as "Decosis_gateway (dds-node .11)"
    participant CID as "Decosis_CID (monitor-node .14)"
    participant HUMS as "Decosis_HUMS (:8080)"
    participant HMI as "Decosis_HMI (:8090)"

    ROS2->>GW5G: "JPEG Frames + MISB KLV (GPS) over 5G Link"
    GW5G->>DGW: "5QI 82 / 5QI 9 Shaped Stream"
    DGW->>CID: "Vehicle Video: PLEVID / GigE Vision (GVSP) + KLV"
    CID->>HMI: "DDS: STANAG4676/Decosis/TrackReport + KLV Position"
    CID->>HUMS: "DDS: P_LDM_Common::DecosisNodeStatus & P_Alarms_PSM::DecosisAlarm"
    DGW->>HUMS: "DDS: P_LDM_Common::DecosisNodeStatus & P_Alarms_PSM::DecosisAlarm"
    HUMS->>DGW: "DDS: P_Video_PSM::DecosisQoSCommand (THROTTLE / RESUME)"
```

- **5.1 Implementace veřejných NGVA AEP-4754 IDL modulů:**
  - Mapování 17 LDM IDL jmenných prostorů (`LDM_Common_1.0`, `Alarms_1.0`, `Video_1.0`, `Video_Tracking_1.0`, `HMI_Presentation_1.0`, `Navigation_Reference_1.0`, `Tactical_Sensor_1.0` aj.) do datových typů CycloneDDS (`DecosisNodeStatus`, `DecosisAlarm`, `DecosisQoSCommand`, `Stanag4676TrackReport`).
  - Řešení praktických úskalí Python vazby CycloneDDS (typová introspekce `IdlStruct`, hloubka historie `KeepLast(32)`, ošetření `InvalidSample` při zanikání instancí).
- **5.2 Oddělení rolí `Decosis_HUMS` a `Decosis_HMI` a zpětnovazební řízení QoS:**
  - **`Decosis_HUMS` (`:8080` – technická diagnostika a řízení):** Sleduje živou propustnost (B/s, kB/s, MB/s), FPS, stav všech NGVA uzlů, zobrazuje NGVA alarmy při výpadku komunikace (`"no connection Decosis CID"`, `"no connection with Decosis video source"`) a umožňuje operátorovi či automatice vyslat DDS příkaz `DecosisQoSCommand` (`THROTTLE` / `RESUME`) k omezení datového toku při degradaci 5G kanálu.
  - **`Decosis_HMI` (`:8090` – taktické rozhraní osádky):** Zobrazuje klasifikované objekty publikované modulem `Decosis_CID` na topiku `STANAG4676/Decosis/TrackReport` spolu s dekódovanými GPS souřadnicemi z KLV metadat.

---

### VI. Experimental Evaluation: Multi-Hour Comparative QoS Campaigns (cca 1.5 strany)
- **6.1 Metodika měření a matice 4× 3hodinových (`10 800 s`) srovnávacích běhů (`decosis-full`):**
  - Všechny 4 běhy proběhly plně automatizovaně z lokálního Forgejo repozitáře (`http://192.168.0.243:3000/mrichter/5gtestbed.git`) přes FIFO frontu SCTEST217 (celkem **12 hodin čistého měření**, **`43 096` aplikačních vzorků**), pokaždé s čistým vytvořením a následným smazáním LXC kontejnerů (`destroy_nodes`) a kompletní archivací do Kadi4Mat (`01-bronze` + `02-silver`):

| Kampaň (`run_id`) | 5G profil (`tc netem`) | DDS QoS (`Reliability` / `Durability`) | Vzorky | Aplikační ztráta | Avg latence | P99 latence | DCPS QoS udál. | RTPS úniky | `chrony` offset | PCAP (`headers_only`) | Compliance verdikt |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **A** (`…a13ec3`) | `5QI 82 URLLC` (`2±0.5 ms`, `0 %` loss) | `RELIABLE` / `TRANSIENT_LOCAL` | `10 796` | **`0.0 %`** | **`7.660 ms`** | **`12.905 ms`** | `36` | **`0`** | `+0.122 ms` | `124.43 MB` | **`PASS`** |
| **B** (`…77cc34`) | `5QI 9 Best Effort` (`25±10 ms`, `1 %` loss) | `RELIABLE` / `TRANSIENT_LOCAL` | `10 796` | **`0.0 %`** | **`32.554 ms`** | **`159.147 ms`** | `36` | **`0`** | `+0.239 ms` | `133.98 MB` | **`FAIL`** *(P99 > 50 ms)* |
| **C** (`…e046f6`) | `5QI 9 Best Effort` (`25±10 ms`, `1 %` loss) | `BEST_EFFORT` / `VOLATILE` | `10 707` | **`0.834 %`** | **`31.066 ms`** | **`44.201 ms`** | `36` | **`0`** | `-0.147 ms` | `130.84 MB` | **`PASS`** |
| **D** (`…655740`) | `5QI 82 URLLC` (`2±0.5 ms`, `0 %` loss) | `BEST_EFFORT` / `VOLATILE` | `10 797` | **`0.0 %`** | **`7.642 ms`** | **`12.932 ms`** | `36` | **`0`** | `+0.100 ms` | `121.24 MB` | **`PASS`** |

- **6.2 Klíčové vědecké závěry z naměřených dat:**
  1. **Trade-off ztrátovost vs. tail latency (Kampaň B vs. C na stejné `5QI 9` lince):**
     - `RELIABLE` (Kampaň B) díky DDSI-RTPS retransmisím (`HEARTBEAT`/`ACKNACK`) **zcela zachránil ztracené pakety (`0.0 %` aplikační ztráta oproti `0.834 %` v Kampani C)**, ale způsobil nárůst P99 latence z **`44.201 ms` na `159.147 ms` (3,6×)** — čímž automatický Compliance Evaluator korektně vyhodnotil **`FAIL` na SLA limitu `50.0 ms`**.
     - To je prakticky použitelné pro návrh NGVA vozidel: pro řídicí/poplašné zprávy (`DecosisAlarm`, `DecosisQoSCommand`) je vhodné `RELIABLE` + `5QI 82`, zatímco pro živé video/telemetrii nad degradovanou `5QI 9` linkou je výhodnější `BEST_EFFORT` (zabrání head-of-line špičkám).
  2. **Režie RTPS na bezeztrátovém kanálu (Kampaň A vs. D na `5QI 82`):**
     - Na čisté `5QI 82 URLLC` lince dosahují `RELIABLE` i `BEST_EFFORT` totožné latence (~`7.65 ms` avg, ~`12.9 ms` P99) a `0.0 %` ztráty, přičemž `BEST_EFFORT` má měřitelně menší kontrolní provoz (PCAP `121.24 MB` vs. `124.43 MB`, resp. `133.98 MB` při retransmisích v Kampani B).
  3. **Ověření izolace, přesnosti času a úspornosti záznamu:**
     - Napříč všemi **12 hodinami** provozu byl `dds_external_rtps_observed_total = 0`.
     - Synchronizace hodin `chrony` NTP se držela v intervalu **`±0.24 ms`** ve všech 4 kampaních.
     - Režim PCAP `headers_only` udržel velikost záznamu na **`121–134 MB` za 3 hodiny běhu** (snadná dlouhodobá archivace v Kadi4Mat i na skromném laboratorním hardwaru).

---

### VII. Conclusion and Future Work (cca 0.5 strany)
- Shrnutí přínosů spojení otevřeného 5G/DDS/NGVA testbedu s automatizovanou FAIR orchestrací v SCTEST217 a Kadi4Mat.
- **Future Work:**
  - Rozšíření na fyzické *Hardware-in-the-Loop* uzly (ARM SBC, reálné 5G modemy, neinvazivní odposlech přes port-mirroring switch),
  - cross-vendor porovnání více DDS implementací (CycloneDDS, FastDDS, RTI Connext),
  - formalizace nadstavby směrem ke standardizovanému digitálnímu stínu / dvojčeti (navazující publikace).

---

## Doporučené obrázky a tabulky do článku ICMT Brno

1. **Fig. 1:** Celkové schéma: podpůrné jádro **SCTEST217** (`Forgejo`, `Orchestrator`, `Prometheus/Grafana`, `Kadi4Mat`) + izolovaný **5Gtestbed** slot (`DDS_ISOLATION_GUARD`).
2. **Fig. 2:** Architektura vozidlového subsystému **Decosis** (ROS 2 + KLV → 5G Gateway → PLEVID/GVSP → CID → NGVA LDM DDS sběrnice → HUMS `:8080` & HMI `:8090`).
3. **Fig. 3:** Grafy z centralizované **Grafany** a CDF / boxplot porovnání latence a ztrátovosti pro 4 tříhodinové scénáře (`5QI 82` vs. `5QI 9` × `RELIABLE` vs. `BEST_EFFORT`).
4. **Tab. 1:** Přehled aplikovaných otevřených standardů (OMG DDS/RTPS, AEP-4754 LDM moduly, STANAG 4676, PLEVID/KLV, 3GPP 5QI, RO-Crate 1.1).
5. **Tab. 2:** Souhrnné výsledky 3hodinových (`10 800 s`) srovnávacích kampaní z Kadi4Mat (`01-bronze` / `02-silver`): počet vzorků, ztrátovost [%], průměrná a P99 latence [ms], počet DCPS QoS událostí, `chrony` offset [ms], RTPS úniky [`0`] a velikost PCAP [MB].
