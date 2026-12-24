# Srovnání `omg-dds/dds-rtps` a 5Gtestbed (Decosis)

Datum: 2026-12-24

## Metodika
- **5Gtestbed:** ověřeno přímo v repozitáři (`site.yml`, `ansible/deploy.yml`, `ansible/run_test.yml`, `testbed.yml`, `Decosis_*/src`, `.agent/rules/`).
- **dds-rtps:** ověřeno klonem repozitáře (commit z 2026-12-10): `test_suite.py` (načten a spočítán), `srcCxx/shape.idl`, `README.md`, `run_tests.sh`, `interoperability_report.py` a konfigurátory vendorů.
- Stavy: ✅ potvrzeno, ⚠️ potvrzeno s upřesněním, ❌ nepotvrzeno / nepřesné, ❓ nelze ověřit.

## Souhrnná tabulka

| # | Oblast | dds-rtps | 5Gtestbed | Stav |
|---|---|---|---|---|
| 1 | Discovery | Konfigurátory vendorů nenastavují peers, spoléhají na výchozí (v praxi multicast) discovery. Výjimka: Connext Micro (`initial_peers`) a HDDS (`UdpMulticast`) | `AllowMulticast=false`, statické `<Peers>` (unicast SPDP/SEDP). Discovery není zakázaná, je jen unicastová. Žádná „Registry service“ pro DDS neexistuje | ⚠️ |
| 2 | Topologie | 100 testů má 2 aplikace, 10 testů 3 aplikace (2 publishery + 1 subscriber), nikdy víc | 4 kontejnery (ROS2, gateway-node 5G, dds-node, monitor-node) plus HMI. V `Peers` jsou 3 adresy, HUMS očekává 3 uzly | ✅ |
| 3 | Provoz mimo DDS | Neřeší se | TCP 5000 (ROS2→gateway přes 5G) a UDP 5100 (PLEVID/GVSP gateway→CID) | ✅ |
| 4 | Chování aplikace | Jednoduchá `shape_main` (publisher nebo subscriber) | Heartbeat `NodeStatus` 1 Hz, `Alarm`, příkazy `QoSCommand` (`THROTTLE`/`RESUME`/`BLOCK`/`UNBLOCK`), vzájemné hlídání gateway↔CID, 8s klouzavé okno | ✅ |
| 5 | Datové typy | `ShapeType`: `@appendable`, `@key string<128> color`, 3× `int32`, `sequence<uint8>` | 4 ručně psané ploché `IdlStruct` bez `@key`, sekvencí a enum (enumerace jsou řetězce). Typenames jsou jen pojmenované podle NGVA, nejsou generované z NGVA IDL | ⚠️ |
| 6 | QoS | 110 ručně definovaných scénářů v 16 kategoriích | `History.KeepLast(32)` u readerů. Parametrizovatelné: Reliability (2) × Durability (2) = 4 kombinace, plus 2 síťové profily 5G | ⚠️ |
| 7 | Síťové prostředí | Bez emulace sítě (procesy na jednom stroji / v LAN) | Emulace 5G přes `tc netem` na gateway-node (delay/jitter/loss/rate) mezi ROS2 a dds-node. Ověřuje `validate_integration.yml` (`netem`, latence ≤ 25 ms) | ✅ |
| 8 | Metriky a monitoring | JUnit XML a xlsx report | Prometheus + Grafana, `/metrics` z HUMS, `dds_discovery_exporter.py`, měření latence a FPS | ✅ |
| 9 | Izolace a bezpečnost | Neřeší | `DDS_ISOLATION_GUARD`, `dds_external_rtps_observed_total == 0`, režimy `strict`/`maintenance`, plán Wazuh a DDS-Security | ✅ |
| 10 | Vendoři | Hlavní cíl: C++, C, Rust, Zig implementace `shape_main` pro více vendorů | `testbed.yml` nabízí `dds_vendor` ∈ {CycloneDDS, FastDDS, ConnextDDS, CoreDX}, ale kód i konfigurace jsou jen pro CycloneDDS (Python `cyclonedds`, `cyclonedds.xml`) | ⚠️ |
| 11 | Jazyk a runtime | Nativní binárky `*_shape_main_linux` | Python 3 + `cyclonedds` (+ ROS 2 Humble u `Decosis_ROS2`) | ✅ |
| 12 | Orchestrace a nasazení | `interoperability_report.py` / `run_tests.sh` spouští procesy (pexpect), timeouty | Proxmox LXC, Ansible, plán na Raspberry Pi | ✅ |
| 13 | Řízení za běhu | Statický scénář | Změna stavu za běhu (`THROTTLE`/`BLOCK`), restart uzlů, režimy izolace | ✅ |
| 14 | Kritérium úspěchu | Návratové kódy a `check_function` nad výstupem aplikací | Latence, FPS, kompletnost dat, stav alertů, 5 fází `validate_integration.sh` včetně izolace | ✅ |
| 15 | Vzájemné hlídání uzlů | Neexistuje | gateway sleduje CID (výpadek ⇒ zastaví stream, alert), CID sleduje gateway | ✅ |

## Podrobnosti

### 1. Discovery ⚠️
- V repozitáři není žádná „Registry service“ pro DDS. Slovo *Registry* se objevuje jen u SCTEST217 (Kadi4Mat/orchestrátor), což s DDS discovery nesouvisí. Pokud myslíte jinou nebo plánovanou službu, doplňte zdroj.
- Skutečný mechanismus: `/etc/cyclonedds.xml` s `AllowMulticast=false` a `Peers` (`site.yml`, `ansible/deploy.yml`). Cyclone v tomto režimu posílá SPDP unicastem na uvedené peery.
- Správná formulace: *„statická unicastová discovery přes `Peers` místo multicastu“*.
- dds-rtps multicast nevynucuje, ale spoléhá na výchozí discovery, protože testy na jednom stroji nebo L2 segmentu běží bez konfigurace peers. V prostředí bez multicastu je nutné upravit konfigurátory vendorů.

### 2. Topologie ✅
- 5Gtestbed: CT 201 (dds-node), CT 202 (ros2-node), CT 203 (gateway-node, 5G), CT 204 (monitor-node), `Decosis_HMI`. Architektura počítá s dalšími uzly a RPi (`05-multi-repo-and-distributed.md`).
- dds-rtps: maximálně 3 aplikace, tedy 1–2 publishery a 1 subscriber. Netestuje topologii ani škálování.

### 3. Provoz mimo DDS ✅
- `01-architecture-overview.md`: TCP 5000 (ROS2→gateway přes 5G) a PLEVID/GVSP UDP 5100.
- Je to zároveň součást izolace (`DDS_ISOLATION_GUARD` blokuje 5000 i 5100 mimo `vmbr20`).

### 4. Chování aplikací ✅
- Potvrzeno v `04-internal-segment-ngva-plevid.md` a v kódu gateway (`THROTTLE` → 0,25 Hz, alert „QoS traffic throttling active“).
- HUMS zobrazuje stav uzlů a posílá `THROTTLE` (`/api/qos/throttle`).

### 5. Datové typy ⚠️
**dds-rtps** používá `ShapeType` (`srcCxx/shape.idl`):
```idl
@appendable
struct ShapeType {
  @key string<128> color;
  int32 x; int32 y; int32 shapesize;
  sequence<uint8> additional_payload_size;
};
```
Je plochý (bez vnoření, union a enum), ale pokrývá XCDR2 appendable, klíče a velké vzorky (`LargeData` posílá 100 000 B).

**5Gtestbed** (`Decosis_gateway/src/ngva_dds.py`, `Decosis_CID/src/ngva_stanag_dds.py`):

| Typ (typename) | Pole |
|---|---|
| `P_LDM_Common.DecosisNodeStatus` | `str node_id, str status, int timestamp_ns, bool video_source_connected, bool cid_connected, bool qos_throttled, float throughput_mb_s, int frames_count, float fps, str detail` |
| `P_Alarms_PSM.DecosisAlarm` | `str alarm_id, str source_node, str category, str state, str message, int timestamp_ns` |
| `P_Video_PSM.DecosisQoSCommand` | `int command_id, str target_node, str action, float max_fps, int timestamp_ns` |
| `STANAG_4676.TrackReport` (jen CID) | `int track_id, int frame_id, str object_type, float confidence, float lat, float lon, float alt, str coordinates_json, int timestamp_ns` |

Zjištění:
- Všechny typy jsou zcela ploché: žádné vnoření, sekvence, union, enum, optional ani pole.
- Žádný `@key`, takže se netestuje lifecycle instancí (dispose/unregister).
- Enumerace NGVA jsou nahrazeny řetězci (`"L_Actual_Alarm_StateType_Unacknowledged"`, `"L_AlarmCategoryType_Warning"`), `action` je řetězec `"THROTTLE"|"RESUME"`.
- `TrackReport` je silně zjednodušený, souřadnice se přenášejí jako JSON v řetězci (`coordinates_json`).
- Extensibility není nastavena (výchozí hodnota).
- Typenames jsou jen pojmenované podle NGVA modulů. Skutečné IDL (`IDL_FILES`) tyto typy neobsahuje, jsou to vlastní typy `Decosis*`. Vendor, který by vygeneroval typy z NGVA IDL, by s nimi nespároval.
- Definice jsou nezávislé kopie v jednotlivých repozitářích (gateway a CID ověřeny, stejné `qos_throttled` pole je i v HMI a HUMS), takže se mohou rozejít.

### 6. QoS ⚠️
**dds-rtps:** 110 testů v 16 kategoriích: CoherentSets 22, Durability 18, OrderedAccess 18, Lifespan 8, Ownership 7, Reliability 6, Partition 5, Deadline 4, DataRepresentation 4, Domain 3, Topic 3, Cft 3, History 3, TimeBasedFilter 2, FinalInstanceState 2, LargeData 2. Nejde o kombinatorickou matici QoS × QoS, ale o ručně vybrané scénáře. Kombinatorická je jen dimenze vendor × vendor (publisher × subscriber).

**5Gtestbed** (`testbed.yml`, `run_test.yml`):
- `qos_reliability` (`RELIABLE`/`BEST_EFFORT`) × `qos_durability` (`TRANSIENT_LOCAL`/`VOLATILE`) = 4 kombinace, výchozí `RELIABLE` + `TRANSIENT_LOCAL`.
- `network_5g_profile`: `5QI 82 URLLC` (delay 2 ms/0,5 ms, rate 50 Mbit) a `5QI 9 Best Effort` (delay 25 ms/10 ms, loss 1 %, rate 10 Mbit).
- Readery mají `History.KeepLast(32)` (invariant projektu).

**Kategorie, které dds-rtps testuje a 5Gtestbed ne:** CoherentSets, OrderedAccess, Lifespan, Ownership, Deadline, Partition, Content Filtered Topic, TimeBasedFilter, DataRepresentation (XCDR1/XCDR2), FinalInstanceState, LargeData.

## Opravy oproti původním tvrzením
1. „Registry services“ → nepotvrzeno, správně je statická unicastová discovery přes `Peers`.
2. „Výhradně multicast“ → výchozí discovery bez konfigurace peers, ne vynucený multicast.
3. „Jen 2 uzly“ → 100 testů má 2 aplikace, 10 testů 3, nikdy víc.
4. „Všechny QoS proti sobě“ → 110 ručně definovaných scénářů v 16 kategoriích.
5. „Asi 3 QoS“ v 5Gtestbed → 4 kombinace Reliability × Durability plus 2 síťové profily.
6. `ShapeType` není triviální: má `@key`, `@appendable` a sekvenci. Dřívější tvrzení, že netestuje klíče a extensibility, neplatilo.
7. Vendor-neutralita 5Gtestbed: výběr vendora je v `testbed.yml`, ale implementace je jen Cyclone.

## Dopad na původní záměr
Současné typy jsou jednodušší než `ShapeType`. Přínos testování nad realistickými daty se proto naplní až po přepsání typů podle `IDL_FILES` (17 balíčků) a vygenerování z nich.

Tedy:
- Pokud chcete skutečně využít dds-rtps, je prvním krokem generování typů z NGVA IDL.
- Samotná abstrakce od vendora pak půjde použít až nad nimi.

## Zbývající nejistoty
- Existence „Registry service“ ve vašem pojetí (mimo tento repozitář nebo plánovaná).
- Nebylo ověřeno, že definice `IdlStruct` v HMI a HUMS jsou totožné s gateway a CID. Podle shodných polí `qos_throttled` jsou pravděpodobně stejné.

## Normativní podklad: abstrakce v NGVA (AEP-4754 Vol. IV, Ed. A V1)
Ověřeno přímo v textu Vol. IV (kap. 3, „Overview“ a 3.1 Scope, str. 21–22; dále kap. 4.2).

**Přesná citace:** „Nations may of course achieve greater portability within their own jurisdictions by standardizing some elements of the execution environment listed or by identifying an abstraction technology, similar to Future Airborne Capability Environment (FACE) or European Component Oriented Architecture (ECOA), to provide a nation specific application hosting environment.“

**Upřesnění oproti formulaci „norma doporučuje“:**
- Je to **možnost pro národní úroveň**, ne požadavek ani doporučení. Vol. IV je navíc celá vedená jako guidance (požadavky se mají číst jako doporučení) a týká se pouze **Crew Terminal** software, ne celého NGVA systému.
- Norma standardizuje jen **IPC rozhraní** (DDS Backbone, kap. 4.3). Přenositelnost je cílena na **úrovni zdrojového kódu**, který se kompiluje a nasazuje pro konkrétní platformu, ne na úrovni binárek.
- Seznam rozhraní, která by mohla být abstrahována, zahrnuje i „Transport, e.g. Shared Memory with DDS“. Standardní strojní rozhraní (např. FACE přes POSIX) norma zatím nedefinuje a ponechává ho jako národní téma (kap. 4.2).

**Dopad na tuto analýzu:**
- Abstrakce od DDS vendora je s NGVA v souladu a norma ji explicitně připouští. Je ale věcí národního/projektového řešení, ne povinnost.
- NGVA sama vendora DDS nefixuje, definuje datový model (IDL) a DDS jako IPC. To podporuje závěr, že základem je **typy generované z NGVA IDL**, a teprve nad nimi případná abstrakce.
- FACE a ECOA jsou konkrétní vzory pro tuto vrstvu. FACE má vlastní Transport Services Segment a datový model s generovanými vazbami, ECOA má komponentový model nezávislý na middleware. Detailní vlastnosti FACE a ECOA jsem v tomto kole neověřoval (norma je jen jmenuje).
