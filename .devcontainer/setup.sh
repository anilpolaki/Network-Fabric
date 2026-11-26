#!/usr/bin/env bash
# One-time setup for GitHub Codespaces / VS Code Dev Containers.
set -euo pipefail
bash -c "$(curl -sL https://get.containerlab.dev)"
bash -c "$(curl -sL https://get-gnmic.openconfig.net)" || echo "gnmic install skipped (Part 8 falls back to the gnmic container)"
docker pull ghcr.io/nokia/srlinux:24.10.1
docker pull ghcr.io/srl-labs/network-multitool
docker pull quay.io/frrouting/frr:9.1.0
sudo modprobe bonding 2>/dev/null || echo "WARN: bonding module unavailable - Part 4 bond on client4 will not form"
sudo modprobe vrf 2>/dev/null || echo "WARN: vrf module unavailable - Part 5 oam VRF on upf1 will not work"
echo
echo "Ready. Example:  cd labs/part-1-underlay && sudo containerlab deploy -t topology.clab.yml"
