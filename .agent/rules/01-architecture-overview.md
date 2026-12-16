---
description: Celková architektura 5G DDS Testbedu a rozdělení na externí a interní segment Decosis.
---

# Architektura systému (`5Gtestbed` + `Decosis`)

Systém je rozdělen na **dvě jasně oddělené síťové a bezpečnostní domény**:

```text
[EXTERNÍ SEGMENT – před gateway]                 [INTERNÍ SEGMENT – za gateway (vmbr20 / NGVA)]
Decosis_ROS2 ──(5G: sim/real, TCP 5000)──▶ Decosis_gateway ──(PLEVID/GVSP UDP 5100)──▶ Decosis_CID
  (CT 202 / RPi)      (CT 203 / 5G)          (CT 201)            ▲                       │
                                                │                └──(NGVA DDS: stav/QoS/Alerty)──▶ Decosis_HUMS
                                                └────────────────────(NGVA DDS)───────────────────▶ (CT 204:8080)
```

## Aktuální topologie v Proxmox VE (`192.168.100.6`)
- **Interní sběrnice:** bridge `vmbr20` (`192.168.20.0/24`, brána `192.168.20.1`, bez fyzického uplinku).
- **CT 201 (`dds-node`, `192.168.20.11`, Debian 12):** `Decosis_gateway` (příjem TCP `5000`, výstup PLEVID UDP `5100`, NGVA DDS).
- **CT 202 (`ros2-node`, `192.168.20.12`, Ubuntu 22.04):** `Decosis_ROS2` (ROS 2 Humble, CycloneDDS, odesílání videa + KLV přes `192.168.20.13`), Evaluator Metrics (`9101`).
- **CT 203 (`gateway-node`, `192.168.20.13`, Ubuntu 22.04):** 5G Core (`Open5GS`) + RAN (`UERANSIM`) + `tc netem` QoS emulace mezi `20.12` a `20.11`.
- **CT 204 (`monitor-node`, `192.168.20.14`, Debian 12, min. `2048 MB` RAM):** `Decosis_CID` (PLEVID UDP `5100`, STANAG 4676), `Decosis_HUMS` (`8080`), Prometheus (`9090`), Grafana (`3000`).
- **Proxmox hostitel (`192.168.100.6` / `192.168.20.1`):** NAT DNAT (`3000`, `8080`, `9090`, `9101`), `DDS_ISOLATION_GUARD` firewall, `dds_isolation_exporter.py` (`192.168.20.1:9105`).

## Rozšiřitelnost
Architektura počítá s přidáváním dalších NGVA uzlů a postupnou distribucí na samostatné počítače (např. Raspberry Pi) i nahrazením simulovaných bloků reálným hardwarem (kamera, reálné 5G, LLM/AI model) při zachování rozhraní mezi segmenty.
