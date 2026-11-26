# Part 3 · Distributed Anycast Gateway & Symmetric IRB

**Level:** Intermediate · **Lab:** [`labs/part-3-irb`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-3-irb) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - Why VNFs and CNFs need a **Distributed Anycast Gateway**
    - **Asymmetric vs. Symmetric IRB** (Integrated Routing and Bridging)
    - The **L3 VNI**, **ip-vrf**, and EVPN **Type 5** (IP Prefix) routes, and how host routes are carried
    - How to trace an inter-subnet East-West packet hop by hop

---

## 1. Why a distributed anycast gateway?

In Part 2 the clients could only talk inside `10.10.10.0/24`. To route between subnets, *something* must be the default gateway.

| Model | Where the gateway lives | Problem in a Telco Cloud |
|---|---|---|
| Centralized (e.g. on the border leaf or a firewall) | One or two boxes | All inter-subnet traffic **trombones** to that box, even when both endpoints are on the same rack. Adds latency and creates a choke point and a failure domain. |
| VRRP pair per subnet | Two leafs | Only the active router forwards. Breaks when a workload moves to a leaf outside the pair. |
| **Distributed Anycast Gateway** | **Every leaf** that has the subnet | **Same gateway IP and same gateway MAC on all leafs.** Routing happens at the first-hop leaf. A VM or pod can move to any leaf without re-ARPing. |

For Telco workloads this matters because:

- **CNF pods reschedule**, and VNFs live-migrate or are re-instantiated on other hosts. The gateway must be the same everywhere.
- The **SBI mesh** (AMF ↔ SMF ↔ UDM ↔ PCF …) is heavily inter-subnet East-West. Each extra hop through a central gateway adds latency on every call flow.
- **Dual-homed NFs** (Part 4) can land on either leaf. Both must route for them.

On SR Linux, the gateway is an `irb0` subinterface with `anycast-gw true`. The virtual MAC comes from the VRRP-style range `00:00:5E:00:01:<VRID>`.

## 2. Asymmetric vs. Symmetric IRB

The two models differ in **where routing happens**: on the ingress leaf only, or on both leafs.

=== "Asymmetric IRB"

    ```mermaid
    flowchart LR
      C1["client1<br/>10.10.10.1"] --> L1
      subgraph L1["leaf1 (ingress)"]
        direction TB
        B10a["bridge VNI 10010"] --> R1["ROUTE"] --> B20a["bridge VNI 10020"]
      end
      L1 == "VXLAN VNI 10020 (L2 VNI of the DESTINATION subnet)" ==> L2
      subgraph L2["leaf2 (egress)"]
        B20b["bridge VNI 10020"]
      end
      L2 --> C3["client3<br/>10.20.20.3"]
    ```

    - The ingress leaf routes **and** bridges into the destination subnet. The egress leaf only bridges.
    - ❌ **Every leaf must have every subnet (VNI)** configured, plus ARP/MAC state for all hosts in all subnets. That doesn't scale with hundreds of service subnets.
    - Return traffic takes a different VNI, hence "asymmetric".

=== "Symmetric IRB"

    ```mermaid
    flowchart LR
      C1["client1<br/>10.10.10.1"] --> L1
      subgraph L1["leaf1 (ingress)"]
        direction TB
        B10a["bridge VNI 10010"] --> R1["ROUTE in ip-vrf tenant-a"]
      end
      L1 == "VXLAN L3 VNI 10100 (per-VRF transit VNI)" ==> L2
      subgraph L2["leaf2 (egress)"]
        direction TB
        R2["ROUTE in ip-vrf tenant-a"] --> B20b["bridge VNI 10020"]
      end
      L2 --> C3["client3<br/>10.20.20.3"]
    ```

    - **Both** leafs route: bridge → route → **L3 VNI** → route → bridge.
    - ✅ A leaf only needs the subnets of **its own** attached hosts, plus one L3 VNI per VRF.
    - ✅ The same VNI is used in both directions.
    - The inner Ethernet header on the L3 VNI carries **router MACs**. The source is leaf1's chassis MAC. The destination is leaf2's router MAC, which leaf2 advertises in the EVPN Router's MAC extended community.

**This lab uses symmetric IRB.** Note that leaf1 has **no** `mac-vrf-20`. It reaches `10.20.20.0/24` purely through the L3 VNI.

## 3. EVPN routes for L3

| Route | Carries | Use |
|---|---|---|
| **Type 2 with IP** (MAC + IP) | MAC, IP, L2 VNI (and in RFC 9135 a **second label = L3 VNI**) | ARP/ND suppression and proxy-ARP. In RFC 9135 symmetric IRB it also installs the /32 host route in the VRF. |
| **Type 5** (IP Prefix, RFC 9136) | IP prefix + L3 VNI + router MAC | Advertises **subnets** (and, on SR Linux, **host /32s**) into the ip-vrf of remote leafs |

!!! info "How SR Linux carries host routes"
    Vendors implement symmetric IRB in two ways:

    - **RT2 with two labels (RFC 9135)**: the MAC/IP route carries both the L2 VNI and the L3 VNI.
    - **RT5 "interface-less" model (RFC 9136)**: the host's ARP entry becomes a /32 in the ip-vrf, which is advertised as a **Type 5 /32** with the L3 VNI. The Type 2 MAC/IP is still sent in the MAC-VRF, carrying only the L2 VNI, for ARP proxy.

    With this lab's config, SR Linux uses the **RT5 interface-less model**:

    - `arp host-route populate dynamic`: each learned ARP entry becomes a /32 host route in `tenant-a`
    - `arp evpn advertise dynamic`: each ARP entry is advertised as an RT2 MAC/IP in the MAC-VRF
    - The ip-vrf advertises its routes (the IRB subnet and the /32s) as **RT5**

    Both approaches give the same forwarding result. Recognize either one in a multi-vendor fabric.

### Why host routes matter

With only subnet routes, leaf1 would send `10.20.20.3` traffic to *any* leaf advertising `10.20.20.0/24`. If several leafs have that subnet, some packets reach the wrong leaf and must be bridged again. That is the East-West trombone. **Host /32s pin traffic to the exact leaf the host sits behind.** This becomes critical for the North-South path in Part 6.

## 4. Lab

### 4.1 Apply

!!! example "Lab: start here"
    ```bash
    cd labs/part-3-irb
    sudo containerlab deploy -t topology.clab.yml   # boots with Parts 1-2 already configured
    ```

    Configure this part by hand as shown below, or apply the finished config in one go:

    ```bash
    ../scripts/apply.sh solution
    ```

=== "leaf1"

    ```text
    # L3 VNI: a *routed* vxlan-interface
    set / tunnel-interface vxlan1 vxlan-interface 100 type routed
    set / tunnel-interface vxlan1 vxlan-interface 100 ingress vni 10100

    # The tenant VRF
    set / network-instance tenant-a type ip-vrf
    set / network-instance tenant-a vxlan-interface vxlan1.100
    set / network-instance tenant-a protocols bgp-evpn bgp-instance 1 vxlan-interface vxlan1.100
    set / network-instance tenant-a protocols bgp-evpn bgp-instance 1 evi 100
    set / network-instance tenant-a protocols bgp-vpn bgp-instance 1 route-target export-rt target:65500:100
    set / network-instance tenant-a protocols bgp-vpn bgp-instance 1 route-target import-rt target:65500:100

    # Anycast gateway for 10.10.10.0/24
    set / interface irb0 subinterface 10 ipv4 address 10.10.10.254/24 anycast-gw true
    set / interface irb0 subinterface 10 anycast-gw virtual-router-id 1
    set / interface irb0 subinterface 10 ipv4 arp learn-unsolicited true
    set / interface irb0 subinterface 10 ipv4 arp host-route populate dynamic
    set / interface irb0 subinterface 10 ipv4 arp evpn advertise dynamic

    # Glue: IRB is a member of BOTH the mac-vrf (bridge side) and the ip-vrf (route side)
    set / network-instance mac-vrf-10 interface irb0.10
    set / network-instance tenant-a interface irb0.10
    ```

=== "leaf2"

    The same as leaf1, **plus** a new segment for client3:

    ```text
    set / tunnel-interface vxlan1 vxlan-interface 20 type bridged
    set / tunnel-interface vxlan1 vxlan-interface 20 ingress vni 10020
    set / network-instance mac-vrf-20 type mac-vrf
    set / network-instance mac-vrf-20 interface ethernet-1/5.0
    set / network-instance mac-vrf-20 interface irb0.20
    set / interface irb0 subinterface 20 ipv4 address 10.20.20.254/24 anycast-gw true
    set / network-instance tenant-a interface irb0.20
    ```

### 4.2 Verify the gateway

```bash
docker exec clab-telco-cloud-client1 ping -c 2 10.10.10.254
docker exec clab-telco-cloud-client1 ip neigh show 10.10.10.254
#  10.10.10.254 dev eth1 lladdr 00:00:5e:00:01:01 REACHABLE   ← anycast MAC
docker exec clab-telco-cloud-client2 ip neigh show 10.10.10.254
#  10.10.10.254 dev eth1 lladdr 00:00:5e:00:01:01 REACHABLE   ← SAME MAC on leaf2
```

### 4.3 Verify the ip-vrf routing table

Have every host ping its gateway once so that each leaf learns ARP entries:

```bash
docker exec clab-telco-cloud-client1 ping -c1 10.10.10.254
docker exec clab-telco-cloud-client2 ping -c1 10.10.10.254
docker exec clab-telco-cloud-client3 ping -c1 10.20.20.254
```

```text
A:leaf1# show network-instance tenant-a route-table ipv4-unicast summary
+-----------------+------+-----------+--------+------------------------------------------+
| Prefix          | ID   | Type      | Active | Next-hop (Type)                          |
+=================+======+===========+========+==========================================+
| 10.10.10.0/24   | 3    | local     | True   | 10.10.10.254 (direct) irb0.10            |
| 10.10.10.1/32   | 3    | arp-nd    | True   | 10.10.10.1 (direct) irb0.10              |
| 10.10.10.2/32   | 0    | bgp-evpn  | True   | 10.0.0.12/32 (indirect/vxlan)            |
| 10.10.10.254/32 | 3    | host      | True   | None (extract)                           |
| 10.20.20.0/24   | 0    | bgp-evpn  | True   | 10.0.0.12/32 (indirect/vxlan)            |
| 10.20.20.3/32   | 0    | bgp-evpn  | True   | 10.0.0.12/32 (indirect/vxlan)            |
+-----------------+------+-----------+--------+------------------------------------------+
```

Things to notice:

- `10.20.20.0/24` is reachable on leaf1 **without** mac-vrf-20 on leaf1. That is symmetric IRB at work.
- `10.10.10.2/32` is a remote **host route** in the *same* subnet as a local one. leaf1 can route to client2 or bridge to it. Bridging wins for same-subnet traffic, but the /32 is what the border leaf will use in Part 6.

```text
A:leaf1# show network-instance default protocols bgp routes evpn route-type 5 summary
A:leaf1# show network-instance default protocols bgp routes evpn route-type 5 prefix 10.20.20.0/24 detail
```

In the detail output, find the **VNI 10100** (the L3 VNI, *not* 10020) and the **Router MAC** extended community (leaf2's chassis MAC).

### 4.4 Trace an inter-subnet East-West flow

```bash
docker exec clab-telco-cloud-client1 traceroute -n 10.20.20.3
#  1  10.10.10.254   ← leaf1 anycast GW (first routing hop)
#  2  10.20.20.254   ← leaf2 anycast GW (second routing hop)
#  3  10.20.20.3
```

Spines don't appear: they are underlay hops inside the VXLAN tunnel.

Capture on the fabric:

```bash
sudo ip netns exec clab-telco-cloud-leaf1 tcpdump -nne -i e1-1 -c 4 udp port 4789 &
docker exec clab-telco-cloud-client1 ping -c 2 10.20.20.3
```

What to read in the capture:

| Field | Value | Why |
|---|---|---|
| Outer IP | `10.0.0.11 → 10.0.0.12` | VTEP to VTEP |
| VNI | **10100** | L3 VNI. The packet was routed on leaf1. |
| Inner src MAC | leaf1's system MAC | The router rewrote it |
| Inner dst MAC | leaf2's router MAC (from the RT5) | Not client3's MAC: leaf2 routes it again |
| Inner TTL | decremented by 1 | One routing hop on leaf1 |

Run the automated checks:

```bash
../scripts/verify.py --part 3
```

## 5. Break it

| Experiment | What to observe |
|---|---|
| Remove `anycast-gw true` from leaf2 irb0.10 and set a normal MAC | client2 now sees a different gateway MAC than client1. Think about what happens to a CNF that moves from leaf1 to leaf2. |
| `delete / interface irb0 subinterface 10 ipv4 arp host-route` on leaf2 | leaf1 loses `10.10.10.2/32`. It still reaches client2 by bridging. Note which /32s the border leaf will miss in Part 6. |
| Shut client3's NIC: `docker exec clab-telco-cloud-client3 ip link set eth1 down` | leaf2's `ethernet-1/5` goes oper-down, the ARP entry is flushed, and `10.20.20.3/32` is withdrawn from leaf1. Bring it back up: the /32 returns only after client3 sends traffic. This is why `learn-unsolicited` and host GARPs matter after a VNF failover. |

## Check yourself

- [ ] client1 and client2 see the **same** gateway MAC `00:00:5e:00:01:01`
- [ ] leaf1 has `10.20.20.0/24` and `10.20.20.3/32` as `bgp-evpn` routes, with no mac-vrf-20 on leaf1
- [ ] Your capture shows VNI **10100** for client1 → client3
- [ ] You can explain why symmetric IRB scales better than asymmetric IRB

**Next:** [Part 4 · Dual-Homed Compute & EVPN Multihoming →](part-4-multihoming.md)
