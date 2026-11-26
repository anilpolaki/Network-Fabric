#!/usr/bin/env bash
# Multi-flow traffic for Part 6: many TCP flows -> many 5-tuples -> many
# VXLAN outer UDP source ports -> spread across both spines.
#
#   ./scripts/flows.sh [server-ip on client2] [parallel-flows] [seconds]
set -euo pipefail
LAB=telco-cloud
SRV_IP=${1:-10.10.10.2}; FLOWS=${2:-16}; SECS=${3:-20}

# One iperf3 server per sender (iperf3 serves one test at a time per port).
docker exec -d "clab-$LAB-client2" iperf3 -s -1 -p 5201
docker exec -d "clab-$LAB-client2" iperf3 -s -1 -p 5202
sleep 1
echo ">>> client1 + client4 -> client2 ($SRV_IP): $FLOWS flows each for ${SECS}s"
docker exec "clab-$LAB-client1" iperf3 -c "$SRV_IP" -p 5201 -P "$FLOWS" -t "$SECS" -b 5M > /dev/null &
docker exec "clab-$LAB-client4" iperf3 -c "$SRV_IP" -p 5202 -P "$FLOWS" -t "$SECS" -b 5M > /dev/null &
wait
echo "Done. Compare out-octets on leaf1 ethernet-1/1 vs ethernet-1/2 (see Part 6)."
