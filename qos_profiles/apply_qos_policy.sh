#!/bin/bash
# Použití: ./apply_qos_policy.sh [interface] (např. uesimtun0 nebo eth0)
DEV=${1:-"uesimtun0"}

echo "[+] Čistím existující qdisc pravidla na rozhraní $DEV..."
tc qdisc del dev $DEV root 2>/dev/null || true

echo "[+] Vytvářím kořenový PRIO qdisc s 3 pásmy..."
tc qdisc add dev $DEV root handle 1: prio bands 3 priomap 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1

echo "[+] Konfiguruji Pásmo 1 (5QI 82 - Delay Critical URLLC)..."
# Zpoždění 10ms, jitter 1ms, ztrátovost 0.01%
tc qdisc add dev $DEV parent 1:1 handle 10: netem delay 10ms 1ms loss 0.01%

echo "[+] Konfiguruji Pásmo 2 (5QI 9 - Best Effort Default)..."
# Zpoždění 80ms, jitter 15ms, ztrátovost 0.5%
tc qdisc add dev $DEV parent 1:2 handle 20: netem delay 80ms 15ms loss 0.5%

echo "[+] Nastavuji filtry podle IP DSCP bitů..."
# DSCP 46 (0x2e -> hex shifted: 0xb8 / Expedited Forwarding) do pásma 1:1
tc filter add dev $DEV parent 1:0 protocol ip prio 1 u32 \
  match ip dsfield 0xb8 0xfc flowid 1:1

# Všechny ostatní pakety spadnou do pásma 1:2 (Best Effort)
tc filter add dev $DEV parent 1:0 protocol ip prio 2 u32 \
  match ip protocol 17 0xff flowid 1:2

echo "[+] QoS profil 5QI 82 / 5QI 9 byl úspěšně aplikován na $DEV."