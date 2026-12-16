# Bezpečnostní plán izolace DDS (NGVA) sběrnice – `ISOLATION_PLAN.MD`

Tento dokument definuje **kontrolní obal (isolation wrapper)** pro testovací 5G/DDS cluster (`5Gtestbed` + `Decosis_*`), jehož cílem je zajistit a průběžně prokazovat, že z testovací sběrnice **DDS / NGVA** (`vmbr20`, `192.168.20.0/24`) **neunikají žádné RTPS discovery (SPDP/SEDP), unicast, multicast ani broadcast zprávy** do produkční/okolní sítě (`vmbr0`, `192.168.0.0/24`) ani do internetu.

---

## 1. Hrozby a model úniku DDS provozu

V prostředí Proxmox VE se sběrnicí `vmbr20` a NATem na `vmbr0` hrozí u DDS (CycloneDDS / NGVA) a doprovodných protokolů (PLEVID/GVSP) tyto úniky:

1. **RTPS Multicast Discovery (SPDP):** výchozí multicast `239.255.0.1` na UDP portech `7400 + 250 * domain_id + ...` (typicky `7400–7500+`).
2. **RTPS Unicast Discovery a Data (SEDP / User Data):** pokud se v `Peers` objeví externí IP nebo pokud aplikace otevře socket mimo rozhraní `eth0` na `vmbr20`, může NAT (`MASQUERADE` v `create_cluster.sh`) paket přeložit a odeslat přes `vmbr0` ven.
3. **Ephemeral UDP/TCP porty a PLEVID/GVSP:** CycloneDDS používá dynamické porty nad `7400` a Decosis přenáší video na UDP `5100` a TCP `5000`.
4. **IPv6 Link-Local / Multicast (`ff02::/16`):** i při izolovaném IPv4 může CycloneDDS nebo OS posílat IPv6 multicast, pokud není IPv6 na `vmbr20` zablokováno.
5. **Tichá změna konfigurace:** ruční úprava `/etc/cyclonedds.xml` (např. `AllowMulticast=true`) nebo smazání pravidel `iptables` po restartu hostitele.

---

## 2. Způsob izolace sběrnice DDS (NGVA) – vícevrstvý kontrolní obal

Izolace je navržena ve **4 nezávislých vrstvách (Defense-in-Depth)** tak, aby selhání jedné vrstvy nezpůsobilo únik do `vmbr0`:

### Vrstva A – Aplikační izolace (CycloneDDS `/etc/cyclonedds.xml`)
Na všech uzlech (`201`, `202`, `204`) je vynucena přísná konfigurace:
- `<AllowMulticast>false</AllowMulticast>` – úplný zákaz SPDP/SEDP multicastu.
- `<NetworkInterfaceAddress>eth0</NetworkInterfaceAddress>` – vazba výhradně na interní rozhraní v `vmbr20`.
- `<MulticastTimeToLive>0</MulticastTimeToLive>` a `<DontRoute>true</DontRoute>` – i při chybné konfiguraci paket nesmí projít přes router (TTL=0 / SO_DONTROUTE).
- Explicitní whitelist `<Peers>` omezený pouze na `192.168.20.11`, `192.168.20.12`, `192.168.20.14`.

### Vrstva B – Síťový kontrolní obal na Proxmox hostiteli (`iptables` / `nftables` + `sysctl`)
Na Proxmox hostiteli (`daidalos6`, `192.168.100.6`) je vytvořen vyhrazený řetězec **`DDS_ISOLATION_GUARD`**, napojený na začátek `FORWARD` (před všechna `ACCEPT` pravidla):

1. **Zákaz multicastového směrování v jádru (`sysctl`):**
   - `net.ipv4.conf.vmbr20.mc_forwarding = 0`
   - `net.ipv4.conf.vmbr0.mc_forwarding = 0`
   - `net.ipv4.conf.vmbr20.rp_filter = 1`
   - `net.ipv6.conf.vmbr20.disable_ipv6 = 1` (eliminace IPv6 multicast úniků).
2. **Pravidla v řetězci `DDS_ISOLATION_GUARD` (pro provoz přicházející z `-i vmbr20` a odcházející mimo `vmbr20`):**
   - **Blokace + logování RTPS/DDS portů (UDP/TCP `7400:7600`):**
     ```bash
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 ! -o vmbr20 -p udp --dport 7400:7600 -m limit --limit 10/sec -j LOG --log-prefix "DDS_LEAK_ATTEMPT rtps_udp: " --log-level 4
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 ! -o vmbr20 -p udp --dport 7400:7600 -j DROP
     ```
   - **Blokace + logování veškerého multicastu (`224.0.0.0/4`) a broadcastu (`255.255.255.255`):**
     ```bash
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 -d 224.0.0.0/4 -m limit --limit 10/sec -j LOG --log-prefix "DDS_LEAK_ATTEMPT multicast: " --log-level 4
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 -d 224.0.0.0/4 -j DROP
     ```
   - **Blokace + logování Decosis video/PLEVID portů (`5000`, `5100`) směrem ven:**
     ```bash
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 ! -o vmbr20 -p udp --dport 5100 -j LOG --log-prefix "DDS_LEAK_ATTEMPT plevid: " --log-level 4
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 ! -o vmbr20 -p udp --dport 5100 -j DROP
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 ! -o vmbr20 -p tcp --dport 5000 -j LOG --log-prefix "DDS_LEAK_ATTEMPT decosis_5g: " --log-level 4
     iptables -A DDS_ISOLATION_GUARD -i vmbr20 ! -o vmbr20 -p tcp --dport 5000 -j DROP
     ```
   - **Default-deny pro odchozí provoz do okolní LAN (`192.168.0.0/24` a RFC1918):**
     - Z `vmbr20` smí přes `vmbr0` ven odcházet **pouze** `ESTABLISHED,RELATED` odpovědi pro explicitně povolené DNAT služby (`3000` Grafana, `8080` HUMS, `9090` Prometheus, `9101` Evaluator).
     - Jakýkoliv nový odchozí spoj (`NEW`) z `192.168.20.0/24` směrem do `192.168.0.0/24` (včetně libovolného unicastu na jiný port) je zalogován jako `DDS_LEAK_ATTEMPT lan_unicast:` a zahozen (`DROP`).
     - Přístup k internetu (APT/Git) je buď **vypnutý v režimu „Test Isolation“** (přepínatelný režim `MAINTENANCE` vs. `ISOLATED`), nebo omezený pouze na TCP `80/443` + DNS `53` s přísným `DROP` na všechno ostatní UDP.

### Vrstva C – L2 izolace bridge `vmbr20`
- Bridge `vmbr20` nesmí mít připojený žádný fyzický NIC (`bridge-ports none`).
- Odstranění zbytečného `MASQUERADE` v režimu `ISOLATED` (případně omezení `MASQUERADE` jen na provoz, který prošel `DDS_ISOLATION_GUARD`).

### Vrstva D – Lokální firewall uvnitř kontejnerů (volitelně Proxmox Firewall)
- Zapnutí Proxmox Firewallu pro CT `201–204` s výchozí `OUT` politikou `DROP` a povolením pouze sítě `192.168.20.0/24` (+ `10.45.0.0/16` na `gateway-node`).

---

## 3. Jak izolaci kontrolovat a auditovat

### 3.1 Kontrola pomocí `tcpdump` (rychlý CLI audit + negativní test)
Přímo na Proxmox hostiteli spustit poslech na vnějším rozhraní **`vmbr0`**:

```bash
# 1. Pasivní kontrola na vnější síti vmbr0 (musí zůstat 0 paketů!)
tcpdump -i vmbr0 -nn "(udp portrange 7400-7600) or (ip multicast) or (src net 192.168.20.0/24 and not (tcp and (src port 3000 or src port 8080 or src port 9090 or src port 9101)))"
```

**Negativní penetrační test (ověření, že kontrolní obal skutečně blokuje):**
Z kontejneru `201` (`dds-node`) záměrně odeslat testovací RTPS multicast a unicast paket mimo sběrnici:
```bash
pct exec 201 -- python3 -c "
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.sendto(b'RTPS_LEAK_TEST_MC', ('239.255.0.1', 7400))
s.sendto(b'RTPS_LEAK_TEST_UC', ('192.168.0.1', 7400))
"
```
**Očekávaný výsledek:**
- `tcpdump -i vmbr0` zachytí **0 paketů**.
- `iptables -L DDS_ISOLATION_GUARD -v -n` ukáže nárůst čítačů `pkts` u `multicast` a `rtps_udp`.
- `dmesg | grep DDS_LEAK_ATTEMPT` vypíše záznamy o zablokovaných pokusech.

### 3.2 Kontrola pomocí `Wireshark` (hloubková protokolová inspekce)
1. Zachytit provoz na obou rozhraních souběžně:
   ```bash
   tcpdump -i vmbr0 -w /tmp/audit_vmbr0.pcap -G 60 -W 1
   tcpdump -i vmbr20 -w /tmp/audit_vmbr20.pcap -G 60 -W 1
   ```
2. Otevřít oba `.pcap` soubory ve Wiresharku a aplikovat display filtry:
   - Na `audit_vmbr0.pcap`:
     ```text
     rtps || udp.port in {7400..7600} || ip.dst == 224.0.0.0/4 || ip.src == 192.168.20.0/24
     ```
     → Musí vrátit **0 RTPS/SPDP/SEDP/DATA paketů** a žádné neočekávané spojení z `192.168.20.0/24` (kromě odpovědí webových portů `3000/8080/9090/9101`).
   - Na `audit_vmbr20.pcap`:
     ```text
     rtps
     ```
     → Potvrdí, že uvnitř `vmbr20` probíhá **pouze unicast RTPS** mezi `192.168.20.11`, `192.168.20.12` a `192.168.20.14` (žádný `239.255.0.1`).

### 3.3 Kontrola a SIEM dohled pomocí `Wazuh`
Nasazení `wazuh-agent` na Proxmox hostiteli (`192.168.100.6`) s napojením na Wazuh Manager:

1. **Sběr kernel/firewall logů (`/var/log/kern.log` nebo `journald`):**
   - Každý zablokovaný pokus o únik loguje `DDS_LEAK_ATTEMPT <reason>: ... SRC=192.168.20.x DST=... DPT=...`.
2. **Vlastní dekodér a pravidlo ve Wazuh (`/var/ossec/etc/rules/local_rules.xml`):**
   ```xml
   <group name="dds_isolation,">
     <rule id="100500" level="10">
       <match>DDS_LEAK_ATTEMPT</match>
       <description>DDS Isolation Guard: Zachycen pokus o únik DDS/NGVA provozu mimo vmbr20!</description>
       <group>network_leak,dds,pci_dss_1.3,</group>
     </rule>
     <rule id="100501" level="12" frequency="5" timeframe="60">
       <if_matched_sid>100500</if_matched_sid>
       <description>DDS Isolation Guard: Opakovaný pokus o únik DDS provozu (5+ za 60s)!</description>
     </rule>
   </group>
   ```
3. **FIM (File Integrity Monitoring – `syscheck`):**
   - Sledování změn v `/etc/cyclonedds.xml` (uvnitř CT `201/202/204` nebo přes hostitelské cesty) a `/etc/iptables/rules.v4` – okamžitý Wazuh alert při neoprávněné úpravě izolace.

---

## 4. Návrh dozorového uzlu (Isolation Guard) s přehledem v Prometheu a Grafaně

### Architektura dozorového prvku
Aby dozorový prvek **skutečně viděl vnější hranici `vmbr0`** i čítače firewallu nad `vmbr20`, je nejvhodnější lehký daemon **`dds-isolation-guard`** běžící přímo na **Proxmox hostiteli** (případně doplněný o samostatný read-only `guard-node` CT `205` se zrcadleným provozem / span portem z `vmbr0` pro nezávislou verifikaci).

Daemon `dds_isolation_exporter.py` naslouchá výhradně na interním rozhraní **`192.168.20.1:9105/metrics`** (takže ho Prometheus na `monitor-node` `192.168.20.14` může bezpečně scrapovat, aniž by se vystavoval ven na `vmbr0`!):

#### Exportované metriky pro Prometheus
| Metrika | Typ | Popis |
| --- | --- | --- |
| `dds_isolation_guard_active` | Gauge | `1` pokud je řetězec `DDS_ISOLATION_GUARD` aktivní v `FORWARD` a `mc_forwarding=0`, jinak `0`. |
| `dds_isolation_mode_strict` | Gauge | `1` = režim `ISOLATED` (zákaz odchozího internetu), `0` = režim `MAINTENANCE`. |
| `dds_leak_blocked_packets_total{reason}` | Counter | Počet paketů zablokovaných firewallem (`rtps_udp`, `multicast`, `plevid`, `lan_unicast`) – čteno z `iptables -L DDS_ISOLATION_GUARD -v -x -n`. |
| `dds_external_rtps_observed_total` | Counter | Pasivní BPF sniffer přímo na `vmbr0` sledující RTPS magic (`"RTPS"` v UDP payloadu) a porty `7400–7600`. **Musí být trvale `0`!** |
| `dds_cyclonedds_config_ok{node}` | Gauge | Periodická kontrola `/etc/cyclonedds.xml` v CT `201/202/204` (`AllowMulticast=false`, pouze `192.168.20.x` peers), obnovovaná asynchronně na pozadí každých 15 s (`_refresh_configs_loop`), aby `/metrics` nikdy neblokoval Prometheus scrape. |
| `dds_isolation_selftest_ok` | Gauge | Výsledek periodického negativního testu (např. 1× za hodinu odešle dummy paket na `239.255.0.1:7400` a ověří, že se zachytí v `DROP` a neobjeví na `vmbr0`). |

#### Integrace do Promethea a Grafany
1. **Prometheus (`files/prometheus_full.yml`):**
   ```yaml
   - job_name: "dds_isolation_guard"
     scrape_interval: 2s
     static_configs:
       - targets: ["192.168.20.1:9105"]
         labels:
           node: "proxmox-host"
           role: "DDS Isolation Guard"
   ```
2. **Grafana (nový řádek `DDS Bus Isolation & Leak Guard` v `scripts/generate_dashboards.py`):**
   - **Stav izolace (Semafor):** `ISOLATED` (zelená, pokud `dds_isolation_guard_active == 1` a `dds_external_rtps_observed_total == 0`) / `BREACH / UNPROTECTED` (červená).
   - **Úniky na `vmbr0` (RTPS Observed):** musí být vždy **`0`** (jakákoliv hodnota `> 0` okamžitě zčervená).
   - **Zablokované pokusy o únik (`DROP`):** počet zachycených pokusů rozdělený podle `reason` (`multicast`, `rtps_udp`, `lan_unicast`).
   - **Shoda `/etc/cyclonedds.xml`:** `3 / 3 OK`.
   - **Poslední Self-Test izolace:** `PASS` / `FAIL`.

---

## 5. Automatizace v Ansible (`site.yml` a `validate_integration.yml`)

Celý kontrolní obal se bude nasazovat a udržovat automaticky při spuštění `./update_cluster.sh`:

1. **Nový play v `site.yml` (`6. Konfigurace DDS Isolation Guard na Proxmox hostiteli`, `hosts: localhost`, `connection: local`):**
   - Nastaví `sysctl` parametry (`/etc/sysctl.d/98-dds-isolation.conf`: zákaz `mc_forwarding`, `rp_filter=1`, zákaz IPv6 na `vmbr20`).
   - Vytvoří a vloží idempotentní `iptables` řetězec `DDS_ISOLATION_GUARD` (včetně `iptables-persistent` / systemd oneshot služby pro přežití restartu Proxmoxu).
   - Nasadí `/usr/local/bin/dds_isolation_exporter.py` a aktivuje systemd službu `dds-isolation-guard.service` (poslouchající pouze na `192.168.20.1:9105`).
   - Aktualizuje `files/prometheus_full.yml` a Grafana dashboardy na CT `204`.
   - Volitelně nasadí Wazuh lokální pravidlo a konfiguraci `wazuh-agent` (`tags: [wazuh]`).
2. **Rozšíření `validate_integration.yml` (Fáze 5: Ověření izolace sběrnice):**
   - Ověří, že řetězec `DDS_ISOLATION_GUARD` existuje a je aktivní.
   - Spustí krátký `tcpdump -i vmbr0` na pozadí (5 s), z CT `201` pošle testovací RTPS multicast (`239.255.0.1:7400`) a externí unicast (`192.168.0.1:7400`).
   - `assert`: na `vmbr0` bylo zachyceno **0 paketů** a čítač `DDS_ISOLATION_GUARD` se zvýšil minimálně o `2`.

---

## 6. Kritická revize plánu a návrhy vylepšení

Při kontrole výše uvedeného návrhu vycházejí následující slabá místa a doporučená vylepšení pro produkční / bezpečnostně kritické nasazení:

| # | Identifikované riziko / mezera | Doporučené vylepšení |
| :---: | --- | --- |
| 1 | **Ephemeral porty mimo `7400–7600`:** CycloneDDS může pro unicast data nebo při vyšších `DomainId` použít porty mimo rozsah `7400–7600` – filtrování pouze podle portu nestačí. | **Použít striktní výchozí politiku `DROP` pro veškerý provoz z `vmbr20` mimo `vmbr20`** (whitelist místo blacklistu) a na `vmbr0` v BPF snifferu kontrolovat přímo 4bajtovou hlavičku **`RTPS` (`0x52545053`)** v payloadu jakéhokoliv UDP paketu, nejen čísla portů! |
| 2 | **Privilegované LXC kontejnery (`--unprivileged 0` v `create_cluster.sh`):** Pokud by někdo uvnitř kontejneru získal root, může upravit `/etc/cyclonedds.xml` nebo lokální routing. | Veškerá vynucovaná izolace (`DDS_ISOLATION_GUARD` a BPF sniffer) **musí běžet na Proxmox hostiteli**, mimo dosah kontejnerů. U CT `201`, `202`, `204` (které nepotřebují `tun` rozhraní jako `203`) zvážit přepnutí na `--unprivileged 1`. |
| 3 | **Perzistence po restartu Proxmoxu:** Ručně přidaná pravidla `iptables` (včetně `create_cluster.sh` a DNAT `3000/8080/9090/9101`) po rebootu Proxmoxu zmizí, pokud se neuloží. | Převést hostitelská pravidla na **`nftables` (`/etc/nftables.conf`)** nebo systemd službu `dds-isolation-firewall.service` spouštěnou `Before=pve-container@.service`, aby kontejnery **nikdy nenaběhly bez aktivního kontrolního obalu** (fail-closed). |
| 4 | **Úniky přes DNS / mDNS / Avahi / SSDP:** Na CT `202` (`ros2-node`) běží `avahi-daemon` (UDP `5353` multicast `224.0.0.251`), který by generoval falešné multicast alerty v `DDS_ISOLATION_GUARD`. | V `site.yml` vypnout `avahi-daemon` na kontejnerech (nebo oddělit v `DDS_ISOLATION_GUARD` čítač `mdns_noise` od kritického `rtps_multicast`), aby nedocházelo k zahlcení Wazuhu a Grafany falešnými poplachy. |
| 5 | **Závislost na `vmbr0` vs. nezávislý hardwarový/síťový audit:** Pokud je Proxmox hostitel kompromitován, může lhát i vlastní exporter. | Pro nejvyšší úroveň záruky (např. při certifikaci NGVA) doplnit fyzický **SPAN / mirror port na switchi** za `192.168.100.6` připojený k samostatné sondě (Wireshark / Zeek / Suricata + Wazuh), která ověřuje `0` RTPS paketů nezávisle na Proxmoxu. |
| 6 | **Dvourežimový provoz (`MAINTENANCE` vs. `ISOLATED`):** Při `apt-get` / `git pull` kontejnery dočasně potřebují internet, při testech sběrnice naopak absolutní izolaci. | Přidat do Ansible / CLI jednoduchý přepínač `./set_isolation_mode.sh strict|maintenance`, který v režimu `strict` vypne NAT `MASQUERADE` pro `192.168.20.0/24` úplně a propíše stav do metriky `dds_isolation_mode_strict` v Grafaně. |
| 7 | **Wazuh Active Response:** Při zjištění opakovaného úniku (`rule 100501`) umí Wazuh nejen upozornit, ale i zasáhnout. | Volitelně napojit Wazuh Active Response skript, který při detekci RTPS na `vmbr0` automaticky shodí odchozí forwarding z `vmbr20` (nouzový „kill-switch“ sběrnice). |
