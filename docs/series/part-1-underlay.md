# Part 1 · Telco Cloud Architecture & the IP Underlay

**Level:** Beginner · **Lab:** [`labs/part-1-underlay`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-1-underlay) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - The roles in a Telco Cloud fabric: **Leaf, Spine, Border Leaf, DC Gateway (DCGW)**
    - Why a Telco Cloud fabric is engineered differently from an enterprise DC
    - How an **eBGP underlay** works, and why **BGP unnumbered (RFC 5549 / RFC 8950)** is the usual choice
    - How to verify loopback reachability and **ECMP** on SR Linux

---

## 1. The building blocks

A Telco Cloud data center is a **Clos fabric**: every leaf connects to every spine, and leafs never connect to each other. Any leaf reaches any other leaf in exactly two hops (leaf → spine → leaf). That makes latency predictable, and you add capacity by adding spines.

```mermaid
flowchart TB
  subgraph WAN["Transport / WAN / Internet"]
    PE["IP/MPLS PE"]
  end
  DCGW["DC Gateway (DCGW)"]
  subgraph FABRIC["Clos fabric"]
    S1[Spine 1]
    S2[Spine 2]
    L1[Leaf 1]
    L2[Leaf 2]
    BL[Border Leaf]
  end
  PE === DCGW
  DCGW === BL
  S1 --- L1 & L2 & BL
  S2 --- L1 & L2 & BL
  L1 --- H1["Compute: UPF / SMF pods"]
  L2 --- H2["Compute: IMS VNFs"]
```

| Role | What it does | What it does **not** do |
|---|---|---|
| **Leaf** (ToR) | Connects compute nodes. Is the VTEP that starts and ends VXLAN tunnels. Hosts tenant gateways (Part 3) and Ethernet Segments (Part 4). | Connect to other leafs |
| **Spine** | Fast IP transit between leafs. In this series it is also the EVPN route reflector. | Hold tenant state: it never sees MAC-VRFs or tenant routes in its FIB |
| **Border Leaf** | A leaf whose "hosts" are the outside world. It terminates tenant VRFs and hands them to the DCGW (Part 6). | Host normal compute (usually) |
| **DCGW** | The edge between the DC and the transport/WAN network. It often maps VXLAN/EVPN to MPLS or SRv6 VPNs, and carries Internet, Gi/SGi/N6 and signalling VRFs. | Run inside the fabric's leaf/spine ECMP |

!!! tip "Why separate the Border Leaf and the DCGW?"
    The fabric scales East-West: more leafs, more spines. The DCGW scales North-South and speaks WAN protocols (MPLS, SR-MPLS, SRv6, large BGP tables). A border leaf keeps those concerns out of the fabric. Leafs never need WAN routing state, and the DCGW never needs per-rack state.

## 2. Why Telco Clouds differ from an enterprise DC

| Dimension | Enterprise DC | Telco Cloud |
|---|---|---|
| **Main traffic direction** | East-West (app ↔ DB ↔ cache) | Mostly **North-South**: subscriber traffic enters at the DCGW, crosses a UPF/firewall/CGNAT chain, and leaves again. East-West is mostly control plane (SBI, Diameter, SIP). |
| **Bandwidth shape** | Bursty, many small flows | Large sustained flows (user plane), often hundreds of Gbps through a few UPF instances |
| **Latency** | "Low on average" | **Deterministic**: tight jitter budgets for voice and URLLC, and for RAN fronthaul/midhaul at edge sites |
| **Availability** | Seconds of reconvergence is usually fine | Sub-second failover. Dual-homed NFs (Part 4), BFD, fast EVPN mass-withdraw |
| **Tenancy** | Departments and applications | Network **slices** and service VRFs: OAM, signalling, user plane, Internet, roaming |
| **Workload networking** | Mostly overlay-only VMs | SR-IOV/DPDK NICs, multiple interfaces per pod (Multus), bonded NICs, VLAN trunks to the host |

Two design consequences follow from this:

1. **The underlay must be simple, deterministic and fast to converge.** That means pure L3, no spanning tree, ECMP everywhere and BFD-backed BGP.
2. **The North-South edge (Border Leaf ⇄ DCGW) is a first-class design problem**, not an afterthought. Parts 6 and 7 cover it.

## 3. The IP underlay

The underlay's only job is to **give every VTEP loopback (`system0`) an equal-cost path to every other loopback**. Everything else (tenants, MACs, VRFs) rides in the overlay.

### Why eBGP and not OSPF/IS-IS?

RFC 7938 (*Use of BGP for Routing in Large-Scale Data Centers*) explains the usual choice:

- One protocol for underlay and overlay, with one set of tools and policies
- BGP's AS_PATH loop prevention works naturally in a Clos fabric
- Failures stay local: a link failure only withdraws the prefixes behind it, with no SPF flood across the fabric

The usual ASN plan, which this lab uses:

- **All spines share one ASN** (`65100`). A path leaf1 → spine1 → leaf2 → spine2 is rejected because spine2 sees its own AS in the path. This stops spines from becoming transit for each other through a leaf.
- **Every leaf gets its own ASN** (`65011`, `65012`, `65013`).
- The **DCGW** has its own ASN (`65200`).

### Numbered vs. unnumbered eBGP

=== "Numbered (classic)"

    Each fabric link gets a `/31` (or `/127`), and BGP peers with the neighbor's address.

    ```text
    set / interface ethernet-1/1 subinterface 0 ipv4 address 192.168.11.1/31
    set / network-instance default protocols bgp neighbor 192.168.11.0 peer-as 65100
    set / network-instance default protocols bgp neighbor 192.168.11.0 peer-group underlay
    ```

    - ✅ Works everywhere, easy to read in `traceroute`
    - ❌ IPAM for every link. 2 × 3 leaf-spine links already need 6 `/31`s, and a real pod needs thousands
    - ❌ Per-neighbor config: re-cabling means config changes

=== "Unnumbered (RFC 5549 / RFC 8950)"

    No IPv4 on fabric links. Each link has only an **IPv6 link-local** address. Neighbors are found with **IPv6 Router Advertisements**, and BGP sessions form over link-local. IPv4 prefixes are advertised with an **IPv6 next hop** (the *Extended Next Hop Encoding* capability).

    ```text
    set / interface ethernet-1/1 subinterface 0 ipv6 admin-state enable
    set / interface ethernet-1/1 subinterface 0 ipv6 router-advertisement router-role admin-state enable
    set / network-instance default protocols bgp dynamic-neighbors interface ethernet-1/1.0 peer-group underlay
    set / network-instance default protocols bgp dynamic-neighbors interface ethernet-1/1.0 allowed-peer-as [ 65100 ]
    set / network-instance default protocols bgp group underlay afi-safi ipv4-unicast ipv4-unicast advertise-ipv6-next-hops true
    set / network-instance default protocols bgp group underlay afi-safi ipv4-unicast ipv4-unicast receive-ipv6-next-hops true
    ```

    - ✅ Zero link IPAM. Every leaf's fabric config is the same except for system0 and the ASN
    - ✅ Cabling-agnostic: `allowed-peer-as` is the only safety check
    - ❌ `traceroute` hops show the loopback or link-local, not a per-link address
    - ❌ Every device in the path must support RFC 8950

!!! note "RFC 5549 vs RFC 8950"
    RFC 8950 obsoletes RFC 5549 and clarifies the encoding for VPN address families. Both names are in common use.

## 4. Lab: build the underlay

### 4.1 Deploy

!!! example "Lab: start here"
    ```bash
    cd labs/part-1-underlay
    sudo containerlab deploy -t topology.clab.yml   # boots with nothing (factory-default SR Linux) already configured
    ```

    Configure this part by hand as shown below, or apply the finished config in one go:

    ```bash
    ../scripts/apply.sh solution
    ```

The hosts come up too, but they have nothing to talk to until Part 2. Each node's config for this part is in `solution/<node>.cfg`.

### 4.2 Read the config

Here is all of `leaf1`'s Part 1 config, in four blocks:

```text
# (1) Fabric links: IPv6 on, RAs on, no IPv4 address
set / interface ethernet-1/1 subinterface 0 ipv6 admin-state enable
set / interface ethernet-1/1 subinterface 0 ipv6 router-advertisement router-role admin-state enable
# ... same for ethernet-1/2

# (2) VTEP / router-id loopback
set / interface system0 subinterface 0 ipv4 address 10.0.0.11/32

# (3) BGP + ECMP
set / network-instance default protocols bgp autonomous-system 65011
set / network-instance default protocols bgp router-id 10.0.0.11
set / network-instance default protocols bgp afi-safi ipv4-unicast multipath maximum-paths 64

# (4) Unnumbered peering, one line per fabric port
set / network-instance default protocols bgp dynamic-neighbors interface ethernet-1/1.0 peer-group underlay
set / network-instance default protocols bgp dynamic-neighbors interface ethernet-1/1.0 allowed-peer-as [ 65100 ]
```

The `all` routing policy accepts everything, so each node advertises its `system0` /32. In production you would export only the loopback prefix-set. Try writing that policy as an exercise at the end of this part.

### 4.3 Verify BGP sessions

```text
A:leaf1# show network-instance default protocols bgp neighbor
-------------------------------------------------------------------------------------
BGP neighbor summary for network-instance "default"
-------------------------------------------------------------------------------------
+----------+---------------------------------+----------+-------+----------+-------------+
| Net-Inst |              Peer               |  Group   | Peer- |  State   |   Uptime    |
|          |                                 |          |  AS   |          |             |
+==========+=================================+==========+=======+==========+=============+
| default  | fe80::18a4:2ff:feff:1%ethernet- | underlay | 65100 | establis | 0d:0h:4m:1s |
|          | 1/1.0                           |          |       | hed      |             |
| default  | fe80::18d2:3ff:feff:1%ethernet- | underlay | 65100 | establis | 0d:0h:4m:1s |
|          | 1/2.0                           |          |       | hed      |             |
+----------+---------------------------------+----------+-------+----------+-------------+
```

Note that the peer is a **link-local address scoped to an interface** (`%ethernet-1/1.0`). That is BGP unnumbered at work.

Check `borderleaf1` as well. It should have **four** sessions: two to the spines (AS 65100) and two to `dcgw1` (AS 65200).

### 4.4 Verify loopbacks and ECMP

```text
A:leaf1# show network-instance default route-table ipv4-unicast summary
+----------------+------+-----------+--------------------+---------------------------------------+
|     Prefix     |  ID  | Route     | Active | Metric     | Next-hop (Type)                       |
|                |      | Type      |        |            |                                       |
+================+======+===========+========+============+=======================================+
| 10.0.0.1/32    | 0    | bgp       | True   | 0          | fe80::..%ethernet-1/1.0 (direct)      |
| 10.0.0.2/32    | 0    | bgp       | True   | 0          | fe80::..%ethernet-1/2.0 (direct)      |
| 10.0.0.11/32   | 4    | host      | True   | 0          | None (extract)                        |
| 10.0.0.12/32   | 0    | bgp       | True   | 0          | fe80::..%ethernet-1/1.0 (direct)      |
|                |      |           |        |            | fe80::..%ethernet-1/2.0 (direct)      |
| 10.0.0.13/32   | 0    | bgp       | True   | 0          | fe80::..%ethernet-1/1.0 (direct)      |
|                |      |           |        |            | fe80::..%ethernet-1/2.0 (direct)      |
| 10.0.0.21/32   | 0    | bgp       | True   | 0          | fe80::..%ethernet-1/1.0 (direct)      |
|                |      |           |        |            | fe80::..%ethernet-1/2.0 (direct)      |
+----------------+------+-----------+--------+------------+---------------------------------------+
```

Things to notice:

- Spine loopbacks (`.1`, `.2`) have **one** next hop: the directly connected spine.
- Remote leaf loopbacks (`.12`, `.13`) have **two** next hops, one per spine. That is the ECMP the overlay will use.
- `dcgw1` (`.21`) also has two next hops from leaf1. On `borderleaf1` it has **two next hops over the two dcgw links**.

Look at one route in detail:

```text
A:leaf1# show network-instance default route-table ipv4-unicast prefix 10.0.0.12/32 detail
A:leaf1# show network-instance default protocols bgp routes ipv4 prefix 10.0.0.12/32
```

In the BGP view you should see **two paths with the same AS_PATH `65100 65012`**, both marked as used for multipath.

### 4.5 Verify the data plane

```text
A:leaf1# ping network-instance default 10.0.0.21 -I 10.0.0.11 -c 3
A:leaf1# traceroute network-instance default 10.0.0.21 -s 10.0.0.11
```

`traceroute` should show **3 hops**: spine → borderleaf1 → dcgw1.

Or run the automated checks:

```bash
../scripts/verify.py --part 1
```

## 5. Break it

| Experiment | Command | What to observe |
|---|---|---|
| Fail a spine uplink | `set / interface ethernet-1/1 admin-state disable` on leaf1, then `commit now` | `10.0.0.12/32` drops to one next hop. How long did it take? |
| Miscabling guard | Change `allowed-peer-as` on leaf1 `ethernet-1/2.0` to `[ 65999 ]` | The session to spine2 stays down. This guard is what protects an unnumbered fabric. |
| Spine-transit protection | `show network-instance default protocols bgp routes ipv4 summary` on spine2 | spine2 never prefers a path through another spine, because of the shared AS 65100 |

Undo each change before moving on (`discard now` in candidate mode, or re-enable the interface).

## Check yourself

- [ ] Every node has `established` sessions to all its fabric neighbors
- [ ] leaf1 reaches `10.0.0.12`, `10.0.0.13` and `10.0.0.21` over **two** ECMP next hops
- [ ] You can explain why both spines use the same ASN
- [ ] You can explain why the DCGW is not just another leaf

!!! question "Exercise"
    Replace the `all` export policy with one that advertises only `10.0.0.0/24` /32 loopbacks. Use a `prefix-set` with mask-length-range `32..32`. What breaks if you forget the `default-action`?

**Next:** [Part 2 · The EVPN-VXLAN Overlay & L2 Tenant Isolation →](part-2-evpn-l2.md)
