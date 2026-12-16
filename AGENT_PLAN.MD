# Plán struktury `.agent/` a `.agent/skills/` pro ochranu architektury (`AGENT_PLAN.MD`)

Cílem této customizace je zajistit, aby při dalším rozvoji (přidávání uzlů, distribuce na více strojů / Raspberry Pi, reálná 5G síť, skutečná kamera na `Decosis_ROS2`, LLM/AI rozpoznávání objektů na `Decosis_CID`, další bezpečnostní prvky) **žádná budoucí úprava nerozbila stávající architekturu, NGVA/PLEVID kontrakty ani izolační vrstvu DDS**.

> **Technická poznámka k Antigravity:**
> Antigravity automaticky vyhledává pravidla a skills v kořenové složce **`.agent/`** (nebo `.agents/`):
> - vždy aktivní pravidla: `AGENTS.md` + `.agent/rules/*.md`
> - on-demand runbooky (skills): **`.agent/skills/<nazev>/SKILL.md`**
> *(Pokud by existovala samostatná složka `.skills/` v kořeni, musela by se navíc explicitně registrovat v `.agent/skills.json`. Doporučuji standardní `.agent/skills/` pro bezúdržbové automatické načítání.)*

---

## 1. Navržená adresářová struktura

```text
5Gtestbed/
├── AGENTS.md                                      # Stručná „ústava projektu“ (vždy načtené invarianty)
└── .agent/
    ├── rules/                                     # Architektonické a bezpečnostní mantinely
    │   ├── 01-architecture-overview.md            # Celková mapa systému (externí vs. interní část)
    │   ├── 02-dds-isolation-and-security.md       # Izolační obal, zákaz úniků, bezpečnostní pravidla
    │   ├── 03-external-segment-ros2-5g.md         # Před gateway: Decosis_ROS2 (kamera/KLV) + 5G (sim/real)
    │   ├── 04-internal-segment-ngva-plevid.md     # Za gateway: PLEVID, NGVA, CID (AI/LLM), HUMS, budoucí uzly
    │   └── 05-multi-repo-and-distributed.md       # Podřízené repozitáře + distribuce na více PC / Raspberry Pi
    └── skills/                                    # On-demand postupy (načítají se jen při práci v dané oblasti)
        ├── cluster-lifecycle/
        │   └── SKILL.md                           # Ansible, stavba, start, stop, restart, mazání clusteru
        ├── dds-isolation-audit/
        │   └── SKILL.md                           # Firewall, strict/maintenance, tcpdump/Wireshark/Wazuh, Fáze 5
        ├── decosis-deploy-and-test/
        │   └── SKILL.md                           # Unit testy, deployment na LXC/RPi, ověření HUMS/QoS/Alertů
        ├── grafana-prometheus-ops/
        │   └── SKILL.md                           # Prometheus scrape, generate_dashboards.py, anti-duplicita sérií
        └── extend-architecture/
            └── SKILL.md                           # Checklist pro nové uzly, RPi, reálnou kameru, 5G a LLM v CID
```

*(Volitelně lze do každého podřízeného repozitáře `Decosis_ROS2/`, `Decosis_gateway/`, `Decosis_CID/`, `Decosis_HUMS/` vložit lokální `AGENTS.md` s kontrakty daného uzlu, protože Antigravity skládá pravidla hierarchicky.)*

---

## 2. Obsah pravidel (`.agent/rules/` + `AGENTS.md`)

### `AGENTS.md` (hlavní nepřekročitelné invarianty)
- **Zákaz úniku DDS:** `AllowMulticast=false`, `DDS_ISOLATION_GUARD` aktivní, `dds_external_rtps_observed_total == 0`.
- **CycloneDDS pravidla:** nepoužívat `from __future__ import annotations` v souborech s `IdlStruct`; všechny `DataReader`y musí používat `KeepLast(32)` + `take(N=64)` + filtraci `InvalidSample`.
- **Oddělený lifecycle repozitářů:** `Decosis_*` jsou samostatné git repozitáře (ignorované v `5Gtestbed/.gitignore`), commity dělat vždy ve správném repozitáři.
- **Regresní brána:** před dokončením úprav vždy ověřit unit testy, `ansible-playbook --syntax-check` a `./validate_integration.sh` (všech 5 fází).

### `01-architecture-overview.md` (celková architektura)
- Jasné oddělení dvou bezpečnostních domén:
  - **Externí doména (před gateway):** `Decosis_ROS2` → 5G síť (simulovaná nebo reálná) → vstupní rozhraní `Decosis_gateway`.
  - **Interní doména (za gateway, `vmbr20` / NGVA sběrnice):** `Decosis_gateway` ↔ `Decosis_CID` ↔ `Decosis_HUMS` ↔ budoucí NGVA uzly.
- Mapování portů, IP adres a síťových cest (včetně DNAT `3000`, `8080`, `9090`, `9101` a interního `192.168.20.1:9105`).

### `02-dds-isolation-and-security.md` (izolační vrstva a bezpečnost)
- Popis kontrolního obalu (`DDS_ISOLATION_GUARD`, `dds-isolation-firewall.service` s `Before=pve-container@.service`, `dds-isolation-guard.service`).
- Režimy `strict` vs. `maintenance` (`set_isolation_mode.sh`).
- Pravidla pro rozšiřování bezpečnosti (Wazuh pravidla/FIM, unprivileged LXC, plánované DDS-Security / šifrování / autentizace uzlů, SPAN sonda).

### `03-external-segment-ros2-5g.md` (externí část – před gateway)
- **Video + KLV vstup:** kontrakt mezi `Decosis_ROS2` a `Decosis_gateway` (dnes 400×400 JPEG 1 Hz + 3 KLV souřadnice, připraveno na **skutečnou kameru** – např. V4L2/RTSP/ROS 2 `sensor_msgs/CompressedImage` – bez změny formátu směrem na bránu).
- **5G transport:** abstrakce nad **simulovanou 5G** (`Open5GS` + `UERANSIM` + `tc netem` na `gateway-node`) i **skutečnou 5G** (fyzický 5G modem / privátní 5G síť) s jednotným DSCP/5QI značkováním (`DSCP 46` / `5QI 82`).

### `04-internal-segment-ngva-plevid.md` (interní část – za gateway)
- **PLEVID / GigE Vision (GVSP/GVCP):** přenos videa + KLV po Ethernetu z `Decosis_gateway` do `Decosis_CID` (a případných dalších odběratelů).
- **NGVA DDS (`IDL_FILES`):** závazné struktury a témata (`NGVA/Decosis/NodeStatus`, `NGVA/Decosis/Alarm`, `NGVA/Decosis/QoSCommand`, `STANAG4676/Decosis/TrackReport`).
- **Povinné vzájemné hlídání:**
  - `Decosis_gateway` při výpadku/`BLOCKED` `Decosis_CID` okamžitě zastaví video stream a hlásí `"no connection Decosis CID"`.
  - `Decosis_CID` při ztrátě zdroje na bráně hlásí `"no connection with Decosis video source"`.
  - QoS `THROTTLE` publikuje Caution alert a používá 8s klouzavé okno pro přesný výpočet FPS/průtoku.
- **Rozšiřitelnost `Decosis_CID` pro LLM/AI:** veškeré rozpoznávání objektů musí jít přes rozhraní `ObjectDetector.detect(jpeg_bytes, klv)` (výměna mock detektoru za lokální/vzdálený VLM/LLM model nesmí měnit PLEVID ani STANAG 4676 vrstvu).

### `05-multi-repo-and-distributed.md` (distribuce a budoucí uzly)
- **Žádné natvrdo zadrátované IP/hostnamy v kódu:** vše konfigurovat přes CLI argumenty, env proměnné a Ansible `inventory.ini` / `proxmox.host.ini`.
- **Podpora heterogenních uzlů (Proxmox LXC + Raspberry Pi ARM64):**
  - oddělení `ansible` skupin podle architektury a role (`[proxmox_lxc]`, `[rpi_nodes]`, `[external_5g_nodes]`, `[internal_ngva_nodes]`),
  - minimalizace nativních závislostí (čistý Python 3 + CycloneDDS, podpora `aarch64` i `amd64`).
- Povinná dokumentace pro každý nový uzel (`README.md`, `FUNCTION.MD`, `IMPLEMENTATION_PLAN.md`, unit testy).

---

## 3. Obsah on-demand skills (`.agent/skills/*/SKILL.md`)

| Skill | Kdy se aktivuje | Co zajistí |
| --- | --- | --- |
| **`cluster-lifecycle`** | Stavba, start, stop, restart, mazání clusteru, úpravy `site.yml` / `create_cluster.sh` / `inventory.ini` | Správné pořadí kroků, kontrola RAM/swapu (CT `204` ≥ 2 GB), zachování NAT portů (`3000/8080/9090/9101`), `ansible-playbook --syntax-check`, bez kolize s Proxmox skripty. |
| **`dds-isolation-audit`** | Práce na izolaci, firewallu, bezpečnosti, Wazuh, Wireshark, `tcpdump` | Přepínání `strict`/`maintenance`, ověření Fáze 5 v `validate_integration.sh`, negativní testy úniku, kontrola `dds_external_rtps_observed_total == 0`, úpravy bezpečnostní politiky bez rozbití DNAT. |
| **`decosis-deploy-and-test`** | Úpravy nebo nasazení `Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID`, `Decosis_HUMS` (a budoucích uzlů) | Spuštění všech unit testů, deployment přes `scp`/`pct push` (nebo SSH na RPi), ověření `/api/status`, `/metrics`, QoS `THROTTLE`/`RESUME`, `BLOCK`/`UNBLOCK` a commit do správného repozitáře. |
| **`grafana-prometheus-ops`** | Úpravy dashboardů, metrik, `prometheus_full.yml` | Použití `scripts/generate_dashboards.py`, `honor_labels: true`, zákaz proměnlivých labelů na gauge metrikách, `max(...)` v PromQL proti zdvojení dlaždic. |
| **`extend-architecture`** | Přidání nového uzlu, Raspberry Pi, reálné kamery, skutečné 5G nebo LLM/AI modelu v `Decosis_CID` | Krok-za-krokem integrační checklist: napojení na `inventory.ini`, CycloneDDS `Peers`, HUMS registrace + `FUNCTION.MD`, Grafana panel, zachování izolační hranice a regresní testy. |

---

## 4. Doporučený postup realizace (fáze)

1. **Fáze 1 – Základní pojistky:** Vytvořit `AGENTS.md` a 5 pravidel v `.agent/rules/`.
2. **Fáze 2 – Provozní skills:** Vytvořit 5 `SKILL.md` v `.agent/skills/` s konkrétními příkazy a ověřovacími kroky.
3. **Fáze 3 – Lokální `AGENTS.md` v `Decosis_*`:** Doplnit krátké kontrakty přímo do repozitářů `Decosis_ROS2`, `Decosis_gateway`, `Decosis_CID` a `Decosis_HUMS` (pro případ, že se otevře jen jeden podřízený repozitář).
4. **Fáze 4 – Ověření:** Otestovat, že Antigravity pravidla a skills automaticky objeví, a zkontrolovat, že celkový objem `always_on` pravidel zůstává kompaktní (hluboko pod limitem `24 KB`/soubor i `20k` tokenů).
