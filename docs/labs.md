# Containerlabs

Every part of the [Telco Cloud Series](series/telco-cloud.md) has a **self-contained lab folder** that boots straight into the state where the previous part ended. All parts share **one topology**, so node names and addresses never change between articles.

[Open in GitHub Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1){ .md-button .md-button--primary } [Browse labs on GitHub](https://github.com/anilpolaki/Network-Fabric/tree/main/labs){ .md-button }

## Labs per part

| Part | Folder | Boots with | You add |
|---|---|---|---|
| 0 | [`part-0-lab-setup`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-0-lab-setup) | factory defaults | n/a: CLI tour |
| 1 | [`part-1-underlay`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-1-underlay) | factory defaults | underlay on all 6 routers |
| 2 | [`part-2-evpn-l2`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-2-evpn-l2) | Part 1 | EVPN overlay, `mac-vrf-10` |
| 3 | [`part-3-irb`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-3-irb) | Parts 1-2 | `tenant-a`, anycast IRB, `mac-vrf-20` |
| 4 | [`part-4-multihoming`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-4-multihoming) | Parts 1-3 | `lag1`, `ES-client4` |
| 5 | [`part-5-multi-vrf-upf`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-5-multi-vrf-upf) | Parts 1-4 | VLAN trunks to upf1, BGP in `tenant-a`, new `oam` VRF |
| 6 | [`part-6-north-south`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-6-north-south) | Parts 1-5 | `tenant-a` on the border leaf, VRF handoff to dcgw1 |
| 7 | [`part-7-ecmp`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-7-ecmp) | Parts 1-6 | no config: traffic and measurement |
| 8 | [`part-8-automation`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-8-automation) | Parts 1-6 | no config: gNMI automation |

Each folder contains:

```text
part-N-<topic>/
├── topology.clab.yml   # the shared topology, with startup configs for Parts 1..N-1
├── configs/            # those startup configs
├── solution/           # what Part N adds (only on the nodes it touches)
├── upf1/               # FRR config for the simulated UPF
└── README.md
```

## Topology

```mermaid
flowchart TB
  subgraph SPINE["Spine layer · AS 65100"]
    S1["spine1<br/>10.0.0.1"]
    S2["spine2<br/>10.0.0.2"]
  end
  subgraph LEAF["Leaf layer"]
    L1["leaf1<br/>AS 65011 · 10.0.0.11"]
    L2["leaf2<br/>AS 65012 · 10.0.0.12"]
    BL["borderleaf1<br/>AS 65013 · 10.0.0.13"]
  end
  GW["dcgw1<br/>AS 65200 · 10.0.0.21"]
  EXT["ext1<br/>192.0.2.10"]
  C1["client1<br/>10.10.10.1"]
  C2["client2<br/>10.10.10.2"]
  C3["client3<br/>10.20.20.3"]
  C4["client4 (bond0)<br/>10.10.10.4"]
  U["upf1 (FRR)<br/>AS 65300 · UE pool 100.64.0.0/16"]

  S1 --- L1 & L2 & BL
  S2 --- L1 & L2 & BL
  BL ==underlay x2==> GW
  BL -.VRF handoff.- GW
  GW --- EXT
  L1 --- C1
  L2 --- C2
  L2 --- C3
  L1 --- C4
  L2 --- C4
  L1 -. "VLAN 100/200" .- U
  L2 -. "VLAN 100/200" .- U
```

## Prerequisites

| Requirement | Notes |
|---|---|
| Linux host (x86_64 preferred), 4+ vCPU / 16 GB RAM | Or a GitHub Codespace (4-core / 16 GB) |
| [Docker](https://docs.docker.com/engine/install/) | |
| [containerlab](https://containerlab.dev/install/) | `bash -c "$(curl -sL https://get.containerlab.dev)"` |
| SR Linux image | `docker pull ghcr.io/nokia/srlinux:24.10.1`, free, no license needed |
| Kernel modules | `sudo modprobe bonding vrf`: the `client4` bond (Part 4) and upf1's `oam` VRF (Part 5) |
| [gnmic](https://gnmic.openconfig.net/) (Part 8, optional) | `bash -c "$(curl -sL https://get-gnmic.openconfig.net)"` |

!!! warning "macOS / Apple Silicon"
    Containerlab needs a Linux kernel. On a Mac, use the Codespace or a Linux VM. Check the [containerlab macOS guide](https://containerlab.dev/macos/) for whether your SR Linux release has a native arm64 image.

!!! info "SR Linux version"
    The configs target **SR Linux 24.10**. SR Linux CLI paths sometimes change between releases (BGP multipath and policy syntax are the usual ones). If a command is rejected on another release, use `?` and `tree` in the CLI to find the new path.

## Workflow

```bash
cd labs/part-3-irb
sudo containerlab deploy -t topology.clab.yml          # starts at the end of Part 2
../scripts/apply.sh solution                           # or configure by hand from the article
../scripts/verify.py --part 3                          # cumulative checks for Parts 1..3
sudo containerlab destroy -t topology.clab.yml --cleanup
```

Only one part's lab runs at a time, because they all use the lab name `telco-cloud`.

To apply a part by hand and see each change:

```text
A:leaf1# enter candidate
A:leaf1# <paste the contents of solution/leaf1.cfg>
A:leaf1# diff
A:leaf1# commit now
```

Node access:

```bash
ssh admin@clab-telco-cloud-leaf1                 # password: NokiaSrl1!
docker exec -it clab-telco-cloud-leaf1 sr_cli
docker exec -it clab-telco-cloud-client1 bash
docker exec -it clab-telco-cloud-upf1 vtysh
```

## Addressing plan

| Item | Value |
|---|---|
| System loopbacks (`system0.0`) | `10.0.0.0/24`: spines `.1-.2`, leafs `.11-.13`, dcgw `.21` |
| Underlay links | IPv6 link-local only (eBGP unnumbered, RFC 8950/5549) |
| Underlay ASNs | spines `65100`, leaf1 `65011`, leaf2 `65012`, borderleaf1 `65013`, dcgw1 `65200` |
| Overlay | iBGP EVPN, AS `65500` (via `local-as`), spines are route reflectors |
| mac-vrf-10 | VNI `10010`, EVI 10, RT `target:65500:10`, subnet `10.10.10.0/24`, GW `.254` |
| mac-vrf-20 | VNI `10020`, EVI 20, RT `target:65500:20`, subnet `10.20.20.0/24`, GW `.254` |
| ip-vrf tenant-a | L3 VNI `10100`, EVI 100, RT `target:65500:100` |
| ip-vrf oam | L3 VNI `10200`, EVI 200, RT `target:65500:200` |
| ES for client4 | `ES-client4`, ESI `01:00:00:00:00:00:00:00:04:01`, all-active, `lag1` |
| upf1 | AS `65300`. VLAN 100 → `tenant-a` (`10.100.{1,2}.0/31`), VLAN 200 → `oam` (`10.200.{1,2}.0/31`) |
| upf1 prefixes | `10.30.30.1/32` (N6), `100.64.0.0/16` (UE pool), `10.200.255.1/32` (OAM) |
| VRF handoff | borderleaf1 `e1-5` `10.255.0.0/31` ⇄ dcgw1 `e1-3` `10.255.0.1/31` |
| External | dcgw1 `e1-4` `192.0.2.1/24`, ext1 `192.0.2.10` |

## For contributors: how the lab folders are generated

The part folders are **generated**. Don't edit them directly.

```text
labs/_source/topology.clab.yml           # the one topology
labs/_source/fragments/partN/<node>.cfg  # what Part N adds per node
labs/_source/upf1/                       # FRR config
```

```bash
python3 labs/build.py           # regenerate labs/part-*/
python3 labs/build.py --check   # CI: fail if the folders are stale
```
