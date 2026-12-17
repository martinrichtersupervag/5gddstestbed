---
name: cluster-lifecycle
description: >-
  Use when creating, starting, stopping, restarting, updating, or deleting the
  5Gtestbed Proxmox cluster or editing Ansible playbooks (site.yml, inventory.ini,
  create_cluster.sh, proxmox.host.ini).
---

# Cluster Lifecycle (Proxmox VE & Ansible)

## Key Locations
- Remote Proxmox host: configured in `proxmox.host.ini` (`proxmox_host=192.168.100.6`, `remote_dir=/root/5gddstestbed`, `ct_ids=201 202 203 204`).
- Remote wrappers (from local PC): `./start_proxmox_cluster.sh`, `./stop_proxmox_cluster.sh`.
- Direct Proxmox host scripts (`/root/5gddstestbed`):
  - `./create_cluster.sh` – creates `vmbr20`, NAT, SSH keys, CT `201–204`, `inventory.ini` (CT `204` MUST have `--memory 2048` minimum!).
  - `./test-connection-cluster.sh` – `ansible all -m ping`.
  - `./update_cluster.sh` – runs `ansible-playbook -i inventory.ini site.yml`.
  - `./start_cluster.sh` / `./start_cluster_less_grafana.sh` – starts services inside running LXC containers.
  - `./stop_cluster.sh` – stops services while keeping LXC containers running.
  - `./restart_cluster.sh` – restarts LXC containers and services.
  - `./delete_cluster.sh` – stops and purges CT `201–204`.

## Safe Change Checklist
1. Never overwrite or collide with Proxmox-side `start_cluster.sh` / `stop_cluster.sh`.
2. Preserve all 4 DNAT port forwards in `site.yml` Play 5: `3000` (Grafana), `8080` (Decosis HUMS), `8090` (Decosis HMI), `9090` (Prometheus), `9101` (Evaluator Metrics), plus the `POSTROUTING MASQUERADE` rule for `192.168.20.0/24` (required for `maintenance` mode).
3. Preserve Play 0 masking of `apt-daily*`, `unattended-upgrades`, and `systemd-timesyncd` (plus `/etc/apt/apt.conf.d/99disable-periodic`) so isolated containers never OOM-freeze or spam DNS in `strict` mode.
4. Preserve Play 6 (`tags: [isolation, security]`) for `DDS_ISOLATION_GUARD`.
4. Preserve `/dev/net/tun` passthrough for CT `203` (`gateway-node`) in `create_cluster.sh` (required for Open5GS `ogstun` and UERANSIM `uesimtun0`).
5. Preserve CycloneDDS unicast `<Peers>` (`192.168.20.11`, `.12`, `.14`) across CT `201`, `202`, `204` in `site.yml`.
6. Always validate Ansible syntax before pushing:
   ```bash
   ansible-playbook -i inventory.ini site.yml --syntax-check
   ```
5. If installing packages inside containers (`apt-get` / `git`), temporarily switch isolation mode:
   ```bash
   ./set_isolation_mode.sh maintenance
   # ... run update ...
   ./set_isolation_mode.sh strict
   ```
6. After any cluster change, run `./validate_integration.sh` and verify all 5 phases pass.
