---
name: dds-isolation-audit
description: >-
  Use when configuring, troubleshooting, or auditing the DDS bus isolation wrapper
  (DDS_ISOLATION_GUARD), switching strict/maintenance mode, running tcpdump/Wireshark/Wazuh
  leak checks, or extending security controls.
---

# DDS Isolation Audit & Security Operations

Reference plan: [ISOLATION_PLAN.MD](../../../ISOLATION_PLAN.MD).

## Components
- Firewall script: `files/dds_isolation_firewall.sh` → installed at `/usr/local/sbin/dds_isolation_firewall.sh` via `dds-isolation-firewall.service` (`Before=pve-container@.service`).
- Exporter & passive `vmbr0` sniffer: `files/dds_isolation_exporter.py` → `dds-isolation-guard.service` on `192.168.20.1:9105/metrics` (internal only!). Note: `/etc/cyclonedds.xml` checks (`pct exec`) run in a background thread (`_refresh_configs_loop`, 15 s) so `/metrics` never blocks Prometheus scrapes.
- Mode switch: `./set_isolation_mode.sh strict|maintenance` (stored in `/etc/dds_isolation_mode`).

## Verification Procedure
1. **Apply via Ansible (idempotent):**
   ```bash
   ansible-playbook -i inventory.ini site.yml --tags isolation
   ```
2. **Run automated Phase 5 negative leak test:**
   ```bash
   ./validate_integration.sh
   ```
   Confirm: `IZOLACE OK: 0 RTPS paketů uniklo na vmbr0`.
3. **Manual `tcpdump` check on external interface `vmbr0`:**
   ```bash
   tcpdump -i vmbr0 -nn "(udp portrange 7400-7600) or (ip multicast) or (src net 192.168.20.0/24 and not (tcp and (src port 3000 or src port 8080 or src port 9090 or src port 9101)))"
   ```
4. **Check live guard metrics and kernel logs:**
   ```bash
   curl -s http://192.168.20.1:9105/metrics
   iptables -L DDS_ISOLATION_GUARD -v -n
   dmesg | grep DDS_LEAK_ATTEMPT | tail -n 20
   ```
5. **Wireshark audit filter on captured `.pcap` from `vmbr0`:**
   `rtps || udp.port in {7400..7600} || ip.dst == 224.0.0.0/4 || ip.src == 192.168.20.0/24`
6. **Wazuh integration:** parse `DDS_LEAK_ATTEMPT` in `local_rules.xml` (rules `100500`/`100501`) and monitor `/etc/cyclonedds.xml` + `/usr/local/sbin/dds_isolation_firewall.sh` with FIM.
