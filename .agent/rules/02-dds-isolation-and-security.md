---
description: Bezpečnostní pravidla izolace DDS (NGVA) sběrnice a ochrana proti úniku paketů na vmbr0.
---

# Izolační vrstva a bezpečnost DDS sběrnice

## Neporušitelné bezpečnostní mantinely
1. **Žádný RTPS/DDS provoz nesmí opustit `vmbr20`:**
   - Zakázán multicast (`224.0.0.0/4`, `239.255.0.1`), broadcast (`255.255.255.255`), RTPS porty (`7400–7600`), PLEVID (`5100`), Decosis 5G (`5000`) i jakýkoliv nový unicast (`NEW`) z `vmbr20` do okolní LAN (`192.168.0.0/16`, `10.0.0.0/8`, `172.16.0.0/12`).
   - Ven z `vmbr20` směrem na `vmbr0` prochází výhradně `ESTABLISHED,RELATED` návratový provoz povolených DNAT portů (`3000`, `8080`, `9090`, `9101`).
2. **Fail-closed při startu hostitele:**
   - `dds-isolation-firewall.service` musí mít `Before=pve-container@.service`, aby kontejnery nikdy nenaběhly bez aktivního `DDS_ISOLATION_GUARD`.
3. **Režimy izolace (`/etc/dds_isolation_mode`):**
   - `strict` (výchozí) – výchozí `DROP` pro veškerý nový odchozí provoz z `vmbr20`.
   - `maintenance` – dočasně povoluje pouze TCP `80/443/22` a DNS `53` pro `apt-get`/`git`; po údržbě vždy přepnout zpět na `strict`.
4. **Kontrola a dohled:**
   - `dds-isolation-guard.service` (`192.168.20.1:9105/metrics`) nesmí být vystaven na `vmbr0`.
   - Jakákoliv úprava firewallu nebo sítě musí projít Fází 5 v `validate_integration.yml` (`dds_external_rtps_observed_total == 0`).
5. **Plánovaný bezpečnostní rozvoj (viz `ISOLATION_PLAN.MD`):**
   - Integrace s **Wazuh** (pravidla na `DDS_LEAK_ATTEMPT` + FIM na `/etc/cyclonedds.xml` a firewall).
   - Přechod na `unprivileged` kontejnery tam, kde není potřeba `tun`, případně DDS-Security (autentizace/šifrování) a nezávislá SPAN sonda.
6. **Zákaz automatických aktualizací a externích timerů uvnitř LXC (`site.yml` Play 0 & Play 5):**
   - Všech 4 kontejnerů musí mít vypnuté a zamaskované `apt-daily.timer`, `apt-daily-upgrade.timer`, `apt-daily.service`, `apt-daily-upgrade.service`, `unattended-upgrades.service` a `systemd-timesyncd.service` + `/etc/apt/apt.conf.d/99disable-periodic` (`APT::Periodic::Enable "0"`). V režimu `strict` bez internetu jinak `unattended-upgrade` uvízne, vyčerpá RAM/swap a zmrazí kontejner i hostitele, a periodické DNS dotazy generují falešné `DDS_LEAK_ATTEMPT` dropy.
   - Play 5 v `site.yml` musí zachovat `POSTROUTING MASQUERADE` pravidlo pro `192.168.20.0/24`, aby fungoval režim `maintenance`.
