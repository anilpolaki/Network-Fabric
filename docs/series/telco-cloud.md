# Telco Cloud Series

A lab-driven path through the **networking** side of Telco Cloud: the data center fabric that carries virtualized and cloud-native network functions (VNFs/CNFs) such as the 5G Core UPF and SMF, IMS, and RAN CU/DU.

Each part has two halves:

- **Concepts**: what the technology is and *why a Telco Cloud needs it*
- **Lab**: build it on Nokia SR Linux with [containerlab](../labs.md), then verify it with real commands. Every part has its own lab folder that boots straight into the state where the previous part ended.

[Open the labs in GitHub Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1){ .md-button .md-button--primary } [Lab guide](../labs.md){ .md-button }

## Roadmap

| Part | Level | Title | Lab milestone |
|---|---|---|---|
| [0](part-0-lab-setup.md) | Beginner | **Lab Setup & SR Linux Basics** | Deploy the bare topology. Learn the SR Linux CLI and the lab workflow. |
| [1](part-1-underlay.md) | Beginner | **Telco Cloud Architecture & the IP Underlay** | eBGP-unnumbered underlay across 2 spines, 2 leafs, a border leaf and a DCGW. Verify loopbacks and ECMP. |
| [2](part-2-evpn-l2.md) | Beginner | **The EVPN-VXLAN Overlay & L2 Tenant Isolation** | iBGP EVPN with spine RRs, `mac-vrf` on the leafs, L2 between compute hosts |
| [3](part-3-irb.md) | Intermediate | **Distributed Anycast Gateway & Symmetric IRB** | `ip-vrf` + anycast IRB. Trace inter-subnet East-West routing. |
| [4](part-4-multihoming.md) | Intermediate | **Dual-Homed Compute & EVPN Multihoming** | LACP bond across leaf1/leaf2 on an all-active ES. Link-failure and split-horizon tests. |
| [5](part-5-multi-vrf-upf.md) | Intermediate | **Multi-VRF Compute & CNF BGP Peering** | A simulated UPF on VLAN trunks into two VRFs, advertising its UE pool by BGP |
| [6](part-6-north-south.md) | Advanced | **North-South Breakout: Border Leaf to DCGW** | VRF handoff to the DCGW. Reach the VNFs and the UE pool from "the Internet". |
| [7](part-7-ecmp.md) | Advanced | **Underlay/Overlay ECMP Hashing** | Multi-flow traffic, VXLAN entropy, polarization, ECMP to a dual-attached CNF |
| [8](part-8-automation.md) | Advanced | **Automated Fabric Validation with gNMI** | gNMI Get/Subscribe, intent-based validation, pre/post change checks |

## How the parts build on each other

```mermaid
flowchart LR
  P0["0 · Lab setup"] --> P1["1 · IP underlay"]
  P1 --> P2["2 · EVPN L2"]
  P2 --> P3["3 · Anycast GW<br/>symmetric IRB"]
  P3 --> P4["4 · Multihoming<br/>(L2-attached compute)"]
  P3 --> P5["5 · Multi-VRF<br/>CNF BGP peering<br/>(L3-attached compute)"]
  P4 --> P6
  P5 --> P6["6 · North-South<br/>Border Leaf ⇄ DCGW"]
  P6 --> P7["7 · ECMP hashing"]
  P7 --> P8["8 · Automated<br/>validation (gNMI)"]
```

## Before you start

1. Start with [Part 0](part-0-lab-setup.md). It sets up your environment and explains the lab workflow.
2. Each part's lab boots with all earlier parts configured, so you can start at any part.
3. Each part ends with a **Check yourself** list. Run `../scripts/verify.py --part <N>` to confirm your lab matches.

!!! note "About command output in these pages"
    The CLI outputs shown are trimmed and representative. Column layout, timers and auto-derived values (route distinguishers, link-local addresses, MACs) will differ in your lab. Look for the *structure* (session states, next-hop counts, route types), not identical bytes.
