# Part 2 · The EVPN-VXLAN Overlay & L2 Tenant Isolation

**Level:** Beginner · **Lab:** [`labs/part-2-evpn-l2`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-2-evpn-l2) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - What a **VTEP** is, and how a **VNI** maps to a **MAC-VRF** (broadcast domain)
    - How EVPN replaces flood-and-learn with a BGP control plane
    - **Route Type 2** (MAC/IP Advertisement) and **Route Type 3** (Inclusive Multicast Ethernet Tag)
    - How BUM traffic is handled with **Ingress Replication**

---

## 1. From underlay to overlay

Part 1 gave every leaf a reachable loopback. Now we build tenant networks **on top of it** that the spines know nothing about.

```mermaid
flowchart LR
  C1["client1<br/>10.10.10.1"] -- "Ethernet frame" --> L1["leaf1<br/>VTEP 10.0.0.11"]
  L1 == "VXLAN: outer IP 10.0.0.11 → 10.0.0.12<br/>UDP/4789, VNI 10010" ==> S["spine1 / spine2<br/>(plain IP routing)"]
  S ==> L2["leaf2<br/>VTEP 10.0.0.12"]
  L2 -- "Ethernet frame" --> C2["client2<br/>10.10.10.2"]
```

### VXLAN encapsulation

```text
+-----------+-----------+-----------+-------------+-------------------------------+
| Outer Eth | Outer IP  | Outer UDP | VXLAN hdr   | Original Ethernet frame       |
| (hop MAC) | VTEP→VTEP | dst 4789  | VNI (24bit) | (client1 MAC → client2 MAC)   |
| 14 B      | 20 B      | 8 B       | 8 B         |                               |
+-----------+-----------+-----------+-------------+-------------------------------+
                                     = 50 bytes of overhead → fabric MTU ≥ 1550 (use 9000+)
```

- **VTEP** (VXLAN Tunnel End Point): the leaf that adds and removes the VXLAN header. On SR Linux this is `tunnel-interface vxlan1`, sourced from `system0`.
- **VNI** (VXLAN Network Identifier): a 24-bit segment ID, so about 16 M segments versus 4094 VLANs.
- **MAC-VRF**: the per-tenant bridge table on the leaf. One MAC-VRF maps to one L2 VNI here (VLAN-based service).

```text
             SR Linux object model (leaf1)
 ┌────────────────────────────────────────────────────────┐
 │ network-instance mac-vrf-10  (type mac-vrf)            │
 │   ├── interface ethernet-1/3.0      ← client1 (access) │
 │   ├── vxlan-interface vxlan1.10     ← VNI 10010        │
 │   └── protocols bgp-evpn  evi 10, RT target:65500:10   │
 └────────────────────────────────────────────────────────┘
```

!!! tip "Telco angle"
    Telco NFs often need **L2 adjacency**: VRRP between VNF instances, keepalive VLANs, legacy VNFs that ARP for floating IPs. Each slice or service gets its own MAC-VRF/VNI. Isolation is enforced by route targets, not by physical separation.

## 2. EVPN: a control plane for MAC addresses

Plain VXLAN (RFC 7348) learns MACs by **flooding** BUM traffic over multicast. EVPN (RFC 7432, and RFC 8365 for VXLAN) **advertises MACs in BGP** instead:

| Route type | Name | When it is sent | What it does |
|---|---|---|---|
| **Type 3** | Inclusive Multicast Ethernet Tag (IMET) | When a MAC-VRF comes up on a VTEP | "I am VTEP 10.0.0.11 and I have VNI 10010. Include me in BUM flooding." This builds the flood list. |
| **Type 2** | MAC/IP Advertisement | When a leaf learns a local MAC (and optionally IP) | "MAC aa:c1:ab:… lives behind VTEP 10.0.0.11, VNI 10010." Remote leafs install it as a *remote* MAC, so no flood-and-learn is needed. |

Both carry:

- **Route Distinguisher (RD)**: makes the route unique (`<router-id>:<evi>`, auto-derived here)
- **Route Target (RT)**: controls which MAC-VRFs import it (`target:65500:10`). **This is the tenant isolation mechanism.**

### BUM handling: Ingress Replication

BUM = **B**roadcast, **U**nknown unicast, **M**ulticast (ARP requests, DHCP and so on).

With **ingress replication** (also called head-end replication), the ingress leaf **makes one unicast VXLAN copy per remote VTEP** in its flood list. The flood list is built from Type 3 routes. No underlay multicast (PIM) is needed.

```mermaid
sequenceDiagram
  participant C1 as client1
  participant L1 as leaf1 (VTEP .11)
  participant L2 as leaf2 (VTEP .12)
  participant LX as leafN (VTEP …)
  Note over L1,LX: Type 3 routes already exchanged → flood list for VNI 10010 = {.12, …}
  C1->>L1: ARP who-has 10.10.10.2 (broadcast)
  L1->>L2: VXLAN unicast copy (VNI 10010)
  L1->>LX: VXLAN unicast copy (VNI 10010)
  L2->>L2: decap, flood to local ports
  Note over L1: leaf1 learned client1 MAC locally → sends Type 2
```

!!! warning "Scale trade-off"
    Ingress replication costs `N-1` copies per BUM packet at the ingress leaf. In a Telco DC with hundreds of VTEPs in one VNI, that adds up. Common mitigations are **ARP/ND suppression** (Part 3), keeping VNIs local to a pod, or underlay multicast / assisted replication (RFC 9574).

## 3. Overlay design choice: iBGP with spine route reflectors

This lab runs the EVPN overlay as **iBGP AS 65500 between loopbacks**, with the **spines as route reflectors**. The underlay stays eBGP.

| Option | Pros | Cons |
|---|---|---|
| **iBGP overlay + spine RR** *(this lab)* | Next hop is never rewritten (it stays the VTEP). Simple RT auto-derivation. Clean underlay/overlay separation. | Spines do RR work. Two ASN schemes. |
| eBGP overlay on the underlay sessions | One session per link, one ASN plan | Spines must keep the EVPN next hop unchanged and must not drop routes for RTs they don't import |

SR Linux uses `local-as 65500` on the `overlay` group, so the overlay sessions are iBGP even though the routers' global ASNs differ.

## 4. Lab

### 4.1 Apply

!!! example "Lab: start here"
    ```bash
    cd labs/part-2-evpn-l2
    sudo containerlab deploy -t topology.clab.yml   # boots with Part 1 already configured
    ```

    Configure this part by hand as shown below, or apply the finished config in one go:

    ```bash
    ../scripts/apply.sh solution
    ```

What changes:

=== "spine1 / spine2"

    ```text
    set / network-instance default protocols bgp group overlay peer-as 65500
    set / network-instance default protocols bgp group overlay local-as as-number 65500
    set / network-instance default protocols bgp group overlay afi-safi evpn admin-state enable
    set / network-instance default protocols bgp group overlay afi-safi ipv4-unicast admin-state disable
    set / network-instance default protocols bgp group overlay route-reflector client true
    set / network-instance default protocols bgp group overlay route-reflector cluster-id 10.0.0.1
    set / network-instance default protocols bgp group overlay transport local-address 10.0.0.1
    set / network-instance default protocols bgp neighbor 10.0.0.11 peer-group overlay
    set / network-instance default protocols bgp neighbor 10.0.0.12 peer-group overlay
    set / network-instance default protocols bgp neighbor 10.0.0.13 peer-group overlay
    ```

=== "leaf1 / leaf2"

    ```text
    # Overlay sessions to both RRs
    set / network-instance default protocols bgp group overlay peer-as 65500
    set / network-instance default protocols bgp group overlay local-as as-number 65500
    set / network-instance default protocols bgp group overlay afi-safi evpn admin-state enable
    set / network-instance default protocols bgp group overlay transport local-address 10.0.0.11
    set / network-instance default protocols bgp neighbor 10.0.0.1 peer-group overlay
    set / network-instance default protocols bgp neighbor 10.0.0.2 peer-group overlay

    # VTEP: VNI 10010 as a bridged vxlan-interface
    set / tunnel-interface vxlan1 vxlan-interface 10 type bridged
    set / tunnel-interface vxlan1 vxlan-interface 10 ingress vni 10010
    set / tunnel-interface vxlan1 vxlan-interface 10 egress source-ip use-system-ipv4-address

    # Access port (untagged) for client1/client2
    set / interface ethernet-1/3 subinterface 0 type bridged

    # The MAC-VRF itself
    set / network-instance mac-vrf-10 type mac-vrf
    set / network-instance mac-vrf-10 interface ethernet-1/3.0
    set / network-instance mac-vrf-10 vxlan-interface vxlan1.10
    set / network-instance mac-vrf-10 protocols bgp-evpn bgp-instance 1 vxlan-interface vxlan1.10
    set / network-instance mac-vrf-10 protocols bgp-evpn bgp-instance 1 evi 10
    set / network-instance mac-vrf-10 protocols bgp-vpn bgp-instance 1 route-target export-rt target:65500:10
    set / network-instance mac-vrf-10 protocols bgp-vpn bgp-instance 1 route-target import-rt target:65500:10
    ```

=== "borderleaf1"

    Overlay sessions only. It has no MAC-VRFs, because it doesn't host compute. Its tenant VRF comes in Part 6.

### 4.2 Verify the overlay sessions

```text
A:leaf1# show network-instance default protocols bgp neighbor 10.0.0.*
```

Expect `10.0.0.1` and `10.0.0.2` **established**, with `evpn` as the negotiated address family.

### 4.3 Verify Type 3: the flood list

```text
A:leaf1# show network-instance default protocols bgp routes evpn route-type 3 summary
---------------------------------------------------------------------------------------
Type 3 Inclusive Multicast Ethernet Tag Routes
+--------+------------------+------------+-------------+-------------+-------------+
| Status | Route-           | Tag-ID     | Originator- | neighbor    | Next-Hop    |
|        | distinguisher    |            | IP          |             |             |
+========+==================+============+=============+=============+=============+
| u*>    | 10.0.0.12:10     | 0          | 10.0.0.12   | 10.0.0.1    | 10.0.0.12   |
| *      | 10.0.0.12:10     | 0          | 10.0.0.12   | 10.0.0.2    | 10.0.0.12   |
+--------+------------------+------------+-------------+-------------+-------------+
```

leaf2's IMET route arrives **twice**, once reflected by each spine. The next hop is **leaf2's VTEP**, unchanged by the RRs.

```text
A:leaf1# show tunnel-interface vxlan1 vxlan-interface 10 bridge-table multicast-destinations destination *
```

This is the ingress-replication flood list. It should contain `10.0.0.12`, VNI `10010`.

### 4.4 Generate traffic and see Type 2

```bash
docker exec -it clab-telco-cloud-client1 ping -c 3 10.10.10.2
```

```text
A:leaf1# show network-instance mac-vrf-10 bridge-table mac-table all
-------------------------------------------------------------------------------------------
Mac-table of network instance mac-vrf-10
+-------------------+----------------------------------+-----------+--------+--------+-----+
|      Address      |           Destination            |   Dest    |  Type  | Active | Aging|
+===================+==================================+===========+========+========+=====+
| AA:C1:AB:11:11:11 | ethernet-1/3.0                   | 2         | learnt | true   | 242  |
| AA:C1:AB:22:22:22 | vxlan-interface:vxlan1.10        | 1234...   | evpn   | true   | N/A  |
|                   | vtep:10.0.0.12 vni:10010         |           |        |        |      |
+-------------------+----------------------------------+-----------+--------+--------+-----+
```

- client1's MAC is **learnt** locally on the access port.
- client2's MAC is **evpn**: installed from a Type 2 route, pointing at VTEP `10.0.0.12`. It has **no aging** because BGP owns it.

```text
A:leaf1# show network-instance default protocols bgp routes evpn route-type 2 summary
A:leaf1# show network-instance default protocols bgp routes evpn route-type 2 detail
```

In the detail output, find the **ESI** (all zeros, meaning single-homed for now), the **MPLS label / VNI** field (`10010`), the **RT** and the **next hop**.

### 4.5 See the packet

```bash
# On the container host: capture on the leaf1 ↔ spine1 veth
sudo ip netns exec clab-telco-cloud-leaf1 tcpdump -nni e1-1 -c 6 udp port 4789
```

You will see `VXLAN, flags [I] (0x08), vni 10010` with the inner `10.10.10.1 > 10.10.10.2: ICMP echo request`. Run it a few times. Sometimes the packet goes via `e1-2` (spine2), because of ECMP. Part 7 explains why.

### 4.6 Tenant isolation test

Temporarily change leaf2's import RT and watch reachability break:

```text
A:leaf2# enter candidate
A:leaf2# set / network-instance mac-vrf-10 protocols bgp-vpn bgp-instance 1 route-target import-rt target:65500:999
A:leaf2# commit now
```

leaf2 now rejects leaf1's Type 2 and Type 3 routes. Its flood list for VNI 10010 empties, and client1 ↔ client2 fails. **The RT is the wall between tenants.** Set it back to `target:65500:10`.

```bash
../scripts/verify.py --part 2
```

## Check yourself

- [ ] Overlay iBGP sessions are up to both RRs on leaf1, leaf2 and borderleaf1
- [ ] You can find leaf2's Type 3 route and the matching multicast-destination
- [ ] client1 ↔ client2 ping works, and leaf1 shows client2's MAC as type `evpn`
- [ ] You can explain how many copies leaf1 makes for one ARP broadcast, and why

!!! question "Exercise"
    Add a second L2 segment, `mac-vrf-30` (VNI 10030), on a VLAN-tagged subinterface `ethernet-1/3.30` on both leafs. Configure `vlan-tagging true` on the port. Subinterface `.0` then needs `vlan encap untagged` to keep working. Add a VLAN interface on client1/client2. Confirm that the MAC tables in mac-vrf-10 and mac-vrf-30 stay independent.

**Next:** [Part 3 · Distributed Anycast Gateway & Symmetric IRB →](part-3-irb.md)
