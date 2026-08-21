#!/bin/bash
# Spustí lokální Open5GS a UERANSIM gNB + UE

echo "[1/3] Restartuji Open5GS Core démony..."
systemctl restart open5gs-amfd open5gs-smfd open5gs-upfd open5gs-nrf

sleep 2

echo "[2/3] Spouštím UERANSIM gNodeB..."
/opt/ueransim/build/nr-gnb -c /etc/5g_gateway/ueransim/gnb.yaml > /var/log/gnb.log 2>&1 &

sleep 3

echo "[3/3] Spouštím UERANSIM UE (vytvoření uesimtun0)..."
/opt/ueransim/build/nr-ue -c /etc/5g_gateway/ueransim/ue.yaml > /var/log/ue.log 2>&1 &

sleep 3
echo "[+] Kontrola rozhraní uesimtun0:"
ip addr show uesimtun0 || echo "[-] Chyba: uesimtun0 se nevytvořilo!"