# Plán: NGVA Registry Service (PCRS) v Decosis_*

Konsolidovaná verze (nahrazuje Revize 1–3). Zdroje: AEP-4754 Vol III, Vol V, Vol VII (Verification & Validation), balíček `Vehicle_Configuration_1.0.zip` (IDL, `Vehicle_Configuration.doc`, `MML5_Test_Results`).

## 1. Normativní základ

| Požadavek / prvek | Zdroj |
|---|---|
| NGVA_INF_094 (CR): subsystémy dodržují Registry Service dle datového modelu; Resource ID a Descriptory přiděluje Registry | Vol III, 4.2.2, s. 31 |
| NGVA_DM_030 (CR): `A_sourceID.A_resourceId` = hodnota od Registry; NGVA_DM_031 (CR): `A_instanceId` volí publikující entita | Vol V, 5.9, s. 64 |
| `A_resourceId = 0` a `A_instanceId = 0` = null asociace (NGVA_DM_033/035/037) → žádný aktivní zdroj nesmí mít `resourceId = 0` | Vol V |
| Modul/doména: `P_Vehicle_Configuration_PSM` | IDL |
| Název topicu = název typu: `P_Vehicle_Configuration_PSM::C_<struct>`, DDS domain 0; odpověď `supplyResourceId` se očekává do 5 s | `MML5_Test_Results/Scripts.zip` (`testbed_script.xml`) |
| Use cases: Register Resource, Request Resource Id, Supply Resource Id, Map Resource ID, Report Id Conflict, Reset Resource, Detect Available/Missing/Surplus Resources, Identify Resource Dependents | `Vehicle_Configuration.doc` |

### Zprávy modulu `P_Vehicle_Configuration_PSM` (IDL)
| Účel | Struktura |
|---|---|
| Žádost o ID (jen UUID) | `C_Registry_Service_requestResourceId` |
| Mapování UUID ↔ ID/Descriptor (od zdroje s uloženým ID) | `C_Registry_Service_resourceIdMapping` |
| Přidělení ID (+ UUID, Descriptor) | `C_Actual_Resource_supplyResourceId` |
| Reset statického zdroje | `C_Actual_Resource_resetStaticResource` |
| Konflikt ID | `C_Actual_Configured_Vehicle_reportIdConflict` (`A_descriptor1/2`, `A_conflictId`) |
| Dynamické zdroje | `C_Actual_Resource_createDynamicResource` / `deleteDynamicResource` |
| Závislosti startu | `C_Actual_Resource_identifyResourceDependants`; atributy `A_dependantResource_sourceID`, `A_reliantResource_sourceID` |
| Stav zdroje | `C_Actual_Resource` (`A_isRegistered`, `A_uuid`, `A_serialNumber`, `A_state`, `A_vehicleRegistry_sourceID`) |
| Stav Registry | `C_Registry_Service` (`A_registeredResource_sourceID[]`) |
| Specifikace zdroje | `C_Resource_Specification` |
| UUID | `T_uuidType {A_MSB, A_LSB}` (2× Int64) |

Typy v kódu se **generují z oficiálního IDL** (`idlc -l py`), žádné vlastní mock typy.

## 2. Současný stav
- `T_IdentifierType {A_resourceId, A_instanceId}` je v `LDM_Common.idl`, ale žádný uzel ho nepoužívá.
- Uzly se identifikují řetězcem `node_id` (`DecosisNodeStatus`, `source_node`, `target_node`); topicy `NGVA/Decosis/*` nenesou `sourceID`.
- Žádná registrace, žádná detekce konfliktů, žádné řízení startu dle závislostí.
- Všechny uzly používají DDS domain 0 (shodné s testovacími skripty).

## 3. Cílová architektura

```mermaid
flowchart LR
  REG["Decosis_Registry (démon, CT 205)"]
  GW[Decosis_gateway] <-- "P_Vehicle_Configuration_PSM" --> REG
  CID[Decosis_CID] <-- "P_Vehicle_Configuration_PSM" --> REG
  HUMS[Decosis_HUMS] <-- "P_Vehicle_Configuration_PSM" --> REG
  HMI[Decosis_HMI] <-- "P_Vehicle_Configuration_PSM" --> REG
  ROS[Decosis_ROS2] -. "5G, TCP 5000" .-> GW
  GW -. "proxy registrace za ROS2" .-> REG
```

`Decosis_Registry` je samostatný repozitář a samostatný systemd démon (`decosis-registry.service`, `Restart=always`), nezávislý na HUMS (restart HUMS neovlivní registraci). Vlastní repo dle pravidla 05: zápis v `5Gtestbed/.gitignore`, `README.md`, `FUNCTION.MD`, `IMPLEMENTATION_PLAN.md`, `AGENTS.md`, `tests/`, `IDL_FILES/Vehicle_Configuration_1.0/`.

## 4. Rozsah Resource ID (4místný)
Norma rozsahy nepředepisuje (pouze `0` = null). Interní schéma Decosis, konfigurovatelné v `vehicle_configuration.json` (ne v kódu):

| Rozsah | Určení | Výchozí přidělení |
|---|---|---|
| `1000–1999` | infrastruktura | Registry **1001** (pevné, konfigurace všech uzlů `REGISTRY_RESOURCE_ID`), HUMS 1101, HMI 1201 |
| `2000–2999` | zpracování a brány | gateway 2001, CID 2101 |
| `3000–3999` | externí zdroje přes proxy | ROS2 3001 |
| `9000–9999` | neprovisionované/dynamické zdroje (hlásí se jako Surplus) | první volné |

- `0` se nikdy nepřidělí. ID z rozsahů se po resetu znovu nepoužije, dokud ho instalátor explicitně neuvolní.
- Třídu rozsahu určuje Registry z `A_serialNumber` v `C_Actual_Resource` (např. `DECOSIS-GATEWAY-01`) podle `vehicle_configuration.json`; žádost `requestResourceId` nese jen UUID. Postup uzlu: nejdřív publikovat `C_Actual_Resource` (`isRegistered=false`, `uuid`, `serialNumber`), potom `requestResourceId`. Registry čeká na odpovídající `C_Actual_Resource` max. 2 s; jinak přidělí z `9000–9999`. Odpověď musí být do 5 s.
- `A_instanceId` volí uzel (NGVA_DM_031).

## 5. Perzistence
**Uzel (statický zdroj):** `$DECOSIS_STATE_DIR/identity.json` (UUID, Resource ID, Descriptor; adresář mimo nasazený kód, Ansible ho nesmí mazat). Algoritmus dle use cases:
1. Má uložené UUID? Ne → vygenerovat 128bit UUID a uložit.
2. Má uložené Resource ID? Ano → publikuje svou specifikaci a pošle `resourceIdMapping` (UUID + Descriptor), Registry se nedotazuje. Ne → `requestResourceId`, čeká na `supplyResourceId`, uloží.
3. Smazání ID/Descriptoru jen na `resetStaticResource` od oprávněného instalátora nebo CLI `--reset-identity`.

**Registry:** perzistentní `uuid → {resourceId, descriptor, serialNumber, first_seen, last_seen}` (SQLite, `/var/lib/decosis_registry`). Stejné UUID dostane vždy stejné ID. Při konfliktu (dvě UUID/Descriptory s jedním ID) publikuje `reportIdConflict` + alarm `NGVA/Decosis/Alarm`; řeší instalátor, ne automatika.

**Decosis_ROS2 (proxy):** UUID generuje a ukládá **gateway** (`proxy_identities.json`, klíč `source_key`, konfigurovatelný, např. `node_id` ze handshake TCP 5000). Gateway za ROS2 žádá Registry, ID uloží, publikuje za něj `C_Actual_Resource` (`A_state` = Running při příchozím streamu, jinak Off). Stejný `source_key` → stejné UUID → stejné ID i po restartu ROS2/5G/gateway. Při výměně HW instalátor smaže záznam (`--reset-proxy <source_key>`). Kód `Decosis_ROS2` se nemění. Soubor je součástí záloh; při jeho ztrátě vznikne nové UUID a původní ID se hlásí jako Surplus.

## 6. Fáze

**Fáze 0 – podklady**
- Zkopírovat IDL do `Decosis_Registry/IDL_FILES/Vehicle_Configuration_1.0/`; spike `idlc -l py` (ověřit zpracování `//@key`); porovnat `LDM_Common.idl` (RTI) s repo variantou (PrismTech).
- Vytvořit `vehicle_configuration.json` (očekávané zdroje, serialNumber, rozsahy, závislosti).
- Doplnit `.agent/rules/04-internal-segment-ngva-plevid.md`.

**Fáze 1 – `Decosis_Registry`**
- `src/decosis_registry_node.py`, `src/registry_store.py`, `src/ngva_vehicle_config_dds.py`; `/metrics` na portu **9107** (porty 9101, 9105 a 9106 jsou obsazeny; ověřit v `files/prometheus_full.yml` před nasazením); žádné proměnné hodnoty v labelech (`registry_registered_resources`, `registry_conflicts_total`, `registry_surplus_resources`).
- DataReadery: `Qos(Policy.History.KeepLast(32))`, `take(N=64)`, filtr `isinstance`; bez `from __future__ import annotations`.
- Heartbeat `NodeStatus` jako ostatní uzly; host/porty/cesty přes CLI/env.
- Testy: Register, Request, Supply (do 5 s), Map, Conflict, Reset, persistence přes restart, 0 se nepřidělí, rozsahy, dynamický rozsah.

**Fáze 2 – sdílený klient** `ngva_registry_client.py` (kopie v každém repu, verze v hlavičce): algoritmus ze sekce 5; stavový automat `Initialising → Waiting_for_Dependant_Resources → Running`. Pokud Registry není dostupné a uzel má uložené ID, běží dál; bez uloženého ID čeká s backoffem a hlásí Caution alarm (Vol III 4.2.3).

**Fáze 3 – uzly**

| Repo | Změny |
|---|---|
| `Decosis_gateway` | klient; proxy registrace ROS2; `sourceID` v publikacích; závislost na CID |
| `Decosis_CID` | klient; `sourceID` v `TrackReport`; alarm při ztrátě Registry |
| `Decosis_HUMS` | zobrazení `C_Registry_Service` a `C_Actual_Resource.A_state`; Missing/Surplus vs. konfigurace; alarm konflikt ID |
| `Decosis_HMI` | klient + zobrazení Descriptorů |
| `Decosis_ROS2` | beze změn (volitelně `source_key` v TCP hlavičce) |

Společně: `node_id: str` zůstává pro zpětnou kompatibilitu, přibývá `source_id`.

**Fáze 4 – infrastruktura (`5Gtestbed`)**
- `inventory.ini` skupina `[registry_nodes]` (CT 205, `192.168.20.15`), `site.yml`/`ansible/*`, `create_cluster.sh`, `start/stop/restart/update`.
- `/etc/cyclonedds.xml` všude: přidat peer `192.168.20.15`, ponechat `AllowMulticast=false`.
- `DDS_ISOLATION_GUARD`: povolit RTPS pro nový host; `dds_external_rtps_observed_total` = 0.
- `files/prometheus_full.yml` (`honor_labels: true`), `python scripts/generate_dashboards.py` (panel Registry, `max(...)`).
- Aktualizovat `README.md`, `.agent/rules/01,04,05`, `AGENTS.md`; Ansible zachová `/var/lib/decosis_*`.

## 7. Ověřovací brána
1. `python -m unittest discover -s <repo>/tests -v` pro všechna dotčená `Decosis_*`.
2. `ansible-playbook -i inventory.ini site.yml --syntax-check`.
3. `./validate_integration.sh` (všech 5 fází) + nová fáze „registrace“: všechny uzly `isRegistered=true`, žádné `resourceId=0`, unikátní ID, stejná ID po restartu Registry/HUMS/ROS2, žádný konflikt, `dds_external_rtps_observed_total == 0`.
4. `apt/git` na CT 205: `./set_isolation_mode.sh maintenance`, po dokončení `strict`.
5. Commity odděleně v každém repu (`Decosis_Registry` nové repo, `origin/main`).

## 8. Rizika
- Single point of failure Registry → uložená ID v uzlech, uzly s ID na Registry nezávisí.
- Změna IDL typů/ID mezi verzemi uzlů → nasazovat všechny najednou (`update_cluster.sh`).
- Zápisy `identity.json` na SD kartě RPi → zapisovat jen při změně.
