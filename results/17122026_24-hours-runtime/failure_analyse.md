# Failure analyse
Po 24hodinovém běhu jsem zkontroloval všech 6 screenshotů v results\17122026 24 hours runtime\ i aktuální stav živého clusteru (192.168.0.233). Systém je momentálně v poruše kvůli jedné hlavní příčině a několika vedlejším problémům:

## 1. Hlavní příčina výpadku: unattended-upgrade v CT 202 (ros2-node) vyčerpalo RAM a zmrazilo kontejner
Co se stalo (pozorováno přímo na Proxmoxu):
* V kontejneru CT 202 (memory: 3072 MB, swap: 2048 MB) běží od 07:32 proces unattended-upgrade (PID 974330, cgroup /lxc/202/ns/system.slice/apt-daily-upgrade.service) spolu s podprocesem http (PID 975420).
  * Protože je cluster v přísném izolačním režimu (DDS_ISOLATION_GUARD strict), kontejner nemá přístup k internetu. unattended-upgrade uvízlo a naalokovalo ~3.0 GiB RSS (5.3 GiB VSZ) — tedy veškerou přidělenou RAM kontejneru.
  * Kontejner CT 202 i samotný Proxmox hostitel (celkem 7.6 GiB RAM, 2.9 GiB ve swapu, load average: 24.87, systemd-journald: Under memory pressure) se dostaly do stavu silného swapování a I/O čekání (folio_wait_bit_common).
* Jak se to projevilo na screenshotech:
  * 194400-Decosis_HUMS_Alert.png: Decosis_ROS2 přestal odpovídat v 18:01:44 (OFFLINE – timeout). Tím následně spadly navazující uzly: Decosis_gateway → DEGRADED (no 5G video source), Decosis_CID → DEGRADED (no connection with Decosis video source).
  * 194400-Decosis_HMI_degraded.png: Decosis_HMI hlásí CID DEGRADED, 0.00 Hz, poslední detekce před 45.7 s (zastaveno na 78544 detekcích).
  * 194400/194600-ClusterHealth-SLA Overview.png & NetworkTraffic.png: ROS2 Node je OFFLINE (zamrzl prometheus-node-exporter i testbed_metrics_exporter), proto 5QI 82 (URLLC) Latency / Jitter ukazují No data a CycloneDDS Config OK (uzly) kleslo z 3 na 2 (případně 1).
  * V čase 19:44:00 (194400-ClusterHealth-SLA Overview.png) způsobil tlak na paměť hostitele dokonce dočasný výpadek scrapování ostatních uzlů (Monitor, 5G Gateway, DDS Isolation Guard: UNPROTECTED), což se v 19:46:00 po uvolnění cache opět zotavilo (ISOLATED, STRICT).

## 2. Vedlejší problém: 14.5 K blokovaných DNS pokusů v DDS_ISOLATION_GUARD
* Co se děje: Na screenshotech NetworkTraffic.png a 194600-ClusterHealth je Zablokované pokusy (DROP): 14.5 K. 
* Příčina (z dmesg na Proxmoxu): Kontejnery 192.168.20.12 (ros2-node) a 192.168.20.14 (monitor-node) posílají každých 5 sekund DNS dotazy na 1.1.1.1:53 a 8.8.8.8:53, které firewall v režimu strict zahazuje (DDS_LEAK_ATTEMPT other_egress).
  * Způsobují to služby na pozadí (apt-daily.timer, apt-daily-upgrade.timer, unattended-upgrades, případně systemd-timesyncd / postfix), které se v izolované síti snaží komunikovat ven.

## 3. Vedlejší problém (paměťový růst): Decosis_HMI drží v paměti všechny historické track_id
 * V hmi_state_store.py se historie self._tracks sice ořezává na MAX_HISTORY = 100, ale slovník self._active_by_id[entry["track_id"]] = entry se nikdy nepromazává.
 * Po 78 545 snímcích (~22,5 hodinách) už má proces decosis_hmi_server.py 161 MB RSS a při vícedenním běhu bude paměť dále lineárně růst.

## 4. Proč na 194400-ClusterHealth ukazovalo DDS Node CPU 99.9 %
* Během I/O a paměťového zahlcení hostitele (load average ~25, 2.9 GiB swapu) docházelo k prodlevám a nárazovému vytížení i na ostatních kontejnerech; v 194600 už bylo DDS Node i Monitor zpět v normálu.
* Doporučený postup nápravy (chceš-li, rovnou provedu)
  * Okamžitě zotavit CT 202: Ukončit/restartovat zaseknutý CT 202 (pct stop 202 --kill / pct start 202) a znovu spustit ./start_cluster.sh + Decosis_ROS2.
  * Trvale v site.yml: Vypnout a zamaskovat unattended-upgrades, apt-daily.timer a apt-daily-upgrade.timer na všech uzlech (v izolovaném testbedu nesmí samovolně spouštět apt), čímž zmizí jak zamrzání CT 202, tak většina ze 14.5 K zbytečných DNS DROPů.
  * Opravit self._active_by_id v hmi_state_store.py: Omezit velikost self._active_by_id (např. držet jen posledních MAX_HISTORY nebo cíle z posledních N sekund), aby Decosis_HMI nezvyšoval spotřebu RAM při dlouhodobém běhu.

## 5.Diagnostika kontejnerů
* Později doběhl výstup z diagnostiky kontejnerů (task-150), který plně potvrzuje výše uvedenou analýzu: v CT 202 jsou ve stavu D procesy apt-get --just-print dist-upgrade, pickup, CRON, decosis_ros2_node.py i init, a Decosis_HMI v CT 204 drží 161 MB RAM (7.6 %). Dejte vědět, pokud mám popsané opravy nasadit a CT 202 zotavit.
* Výstup z task-141 rovněž potvrdil stav procesů (všechny služby běží kromě Decosis_ROS2 v CT 202, který je ve stavu Dsl). 