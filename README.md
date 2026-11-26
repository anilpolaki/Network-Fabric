# Network Fabric

Hands-on **Telco Cloud** networking: EVPN-VXLAN data center fabrics for 5G Core and other network functions, built on **Nokia SR Linux** with **containerlab**.

**Read the series:** https://anilpolaki.github.io/Network-Fabric/

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

## Telco Cloud series

| Part | Topic | Lab |
|---|---|---|
| 0 | Lab Setup & SR Linux Basics | [labs/part-0-lab-setup](labs/part-0-lab-setup) |
| 1 | Telco Cloud Architecture & the IP Underlay | [labs/part-1-underlay](labs/part-1-underlay) |
| 2 | The EVPN-VXLAN Overlay & L2 Tenant Isolation | [labs/part-2-evpn-l2](labs/part-2-evpn-l2) |
| 3 | Distributed Anycast Gateway & Symmetric IRB | [labs/part-3-irb](labs/part-3-irb) |
| 4 | Dual-Homed Compute & EVPN Multihoming | [labs/part-4-multihoming](labs/part-4-multihoming) |
| 5 | Multi-VRF Compute & CNF BGP Peering | [labs/part-5-multi-vrf-upf](labs/part-5-multi-vrf-upf) |
| 6 | North-South Breakout: Border Leaf to DCGW | [labs/part-6-north-south](labs/part-6-north-south) |
| 7 | Underlay/Overlay ECMP Hashing | [labs/part-7-ecmp](labs/part-7-ecmp) |
| 8 | Automated Fabric Validation with gNMI | [labs/part-8-automation](labs/part-8-automation) |

Each lab folder boots straight into the state where the previous part ended:

```bash
cd labs/part-3-irb
sudo containerlab deploy -t topology.clab.yml
../scripts/apply.sh solution        # or configure by hand following the article
../scripts/verify.py --part 3
```

## Repository layout

| Path | What |
|---|---|
| `docs/` | The site (MkDocs Material), published to GitHub Pages by `.github/workflows/docs.yml` |
| `labs/part-*/` | Generated, self-contained lab per part |
| `labs/_source/` | Single source: topology template and per-part config fragments |
| `labs/build.py` | Regenerates `labs/part-*/` (`--check` runs in CI) |
| `labs/scripts/` | `apply.sh`, `verify.py`, `gnmi_validate.py`, traffic generators |
| `.devcontainer/` | Codespaces / Dev Container with containerlab preinstalled |
