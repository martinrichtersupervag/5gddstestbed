---
description: Celková architektura 5G DDS Testbedu a rozdělení na externí a interní segment Decosis.
---

# Architektura systému (`5Gtestbed` + `Decosis`)

Systém je rozdělen na **dvě jasně oddělené síťové a bezpečnostní domény**:

```text
[EXTERNÍ SEGMENT – před gateway]                 [INTERNÍ SEGMENT – za gateway (vmbr20 / NGVA 1.0 XCDR2)]
Decosis_ROS2 ──(5G: DC5G TCP 5000)──▶ Decosis_gateway ──(PLEVID/GVSP UDP 5100)──▶ Decosis_CID (2101)
  (CT 202 / RPi)  (CT 203 / 5G)        (CT 201, ID 2001+proxy 3001)                  ├──▶ Decosis_HUMS (1101, :8080)
                                              │                                      ├──▶ Decosis_HMI  (1201, :8090)
                                              └──────(NGVA 1.0 XCDR2 DDS)────────────┴──▶ Decosis_Registry (1001, CT 205:9107)
```

## Aktuální topologie v Proxmox VE
- **Interní sběrnice:** bridge `vmbr20` (`192.168.20.0/24`, brána `192.168.20.1`, bez fyzického uplinku).
- **CT 201 (`dds-node`, `192.168.20.11`, Debian 12):** `Decosis_gateway` (Resource ID `2001` + proxy `3001` pro `Decosis_ROS2`, příjem TCP `5000`, výstup PLEVID UDP `5100`, NGVA XCDR2).
- **CT 202 (`ros2-node`, `192.168.20.12`, Ubuntu 22.04):** `Decosis_ROS2` (ROS 2 Humble, externí 5G segment bez přímého NGVA DDS, odesílání videa + KLV přes `192.168.20.13`), Evaluator Metrics (`:9101`).
- **CT 203 (`gateway-node`, `192.168.20.13`, Ubuntu 22.04):** 5G Core (`Open5GS`) + RAN (`UERANSIM`) + `tc netem` QoS emulace mezi `20.12` a `20.11`.
- **CT 204 (`monitor-node`, `192.168.20.14`, Debian 12, min. `2048 MB` RAM):** `Decosis_CID` (`2101`), `Decosis_HUMS` (`1101`, `:8080`), `Decosis_HMI` (`1201`, `:8090` – taktická mapa detekcí z CID), Prometheus (`:9090`), Grafana (`:3000`), `dds-discovery-exporter` (`:9106`).
- **CT 205 (`registry-node`, `192.168.20.15`, Debian 12):** `Decosis_Registry` (`1001`, NGVA PCRS démon, `/status` a `/metrics` na `:9107`).
- **Proxmox hostitel (`192.168.20.1`):** NAT DNAT (`3000`, `8080`, `8090`, `9090`, `9101`), `DDS_ISOLATION_GUARD` firewall, `dds_isolation_exporter.py` (`192.168.20.1:9105`).

## Rozšiřitelnost
Architektura počítá s přidáváním dalších NGVA uzlů a postupnou distribucí na samostatné počítače (např. Raspberry Pi) i nahrazením simulovaných bloků reálným hardwarem (kamera, reálné 5G, LLM/AI model) při zachování rozhraní mezi segmenty.
