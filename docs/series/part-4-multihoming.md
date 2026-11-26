# Part 4 · Dual-Homed Compute & EVPN Multihoming

**Level:** Intermediate · **Lab:** [`labs/part-4-multihoming`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-4-multihoming) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - Why Telco compute is **dual-homed active-active**, and how an LACP bond spans two leafs
    - **Ethernet Segments (ES / ESI)** and EVPN **Type 1** (Ethernet Auto-Discovery) and **Type 4** (Ethernet Segment) routes
    - **Designated Forwarder (DF)** election, **split-horizon** (local bias), **aliasing** and **mass withdraw**
    - How to test link failure and watch the control plane react

---

## 1. Why multihoming matters for Telco NFs

A UPF or SBC instance that loses its only uplink drops calls and sessions. Telco compute nodes therefore attach to **two leafs**, usually with:

- **LACP bonding** (`802.3ad`) across two NIC ports, one to each leaf. The host sees *one* logical link with twice the bandwidth.
- Or **SR-IOV VFs** on two PFs with bonding in the VNF. The network design is the same.

The classic answer was **MC-LAG / vPC / MLAG**: two leafs pretend to be one switch, with a peer-link between them. EVPN multihoming (RFC 7432 §8, RFC 8365) does the same thing **with no peer-link**, using standard BGP routes. It also works with more than two leafs.

```mermaid
flowchart TB
  S1[spine1]; S2[spine2]
  L1["leaf1<br/>ES-client4"]; L2["leaf2<br/>ES-client4"]; L3["leaf3 / borderleaf1<br/>(remote VTEP)"]
  S1 --- L1 & L2 & L3
  S2 --- L1 & L2 & L3
  subgraph host["client4"]
    B["bond0 (802.3ad)<br/>10.10.10.4"]
  end
  L1 -- "e1-4 · lag1" --- B
  L2 -- "e1-4 · lag1" --- B
```

The trick: leaf1 and leaf2 configure `lag1` with the **same LACP system-id and admin-key**. client4's bond receives identical LACP partner info on both ports and puts both into one aggregator.

## 2. EVPN multihoming building blocks

### Ethernet Segment and ESI

An **Ethernet Segment** is the set of links that connect one device (client4) to several PEs. It is identified by a 10-byte **ESI**, which must be **the same on all leafs** in the segment:

```text
ESI-client4 = 01:00:00:00:00:00:00:00:04:01
              ^^ type 01 = based on the LACP system-id (here set manually)
```

### The two new route types

| Route | Sent by | Purpose |
|---|---|---|
| **Type 4: Ethernet Segment** | Every PE attached to the ES | "I am attached to ESI X." Used **only between those PEs** (auto-derived ES-Import RT) to discover each other and **elect a DF**. |
| **Type 1: Ethernet A-D per ES** | Every PE on the ES | "I can reach ESI X." Carries the **all-active/single-active** flag and the ESI label. If the ES fails, withdrawing this **one** route invalidates every MAC behind it at once (**mass withdraw**). |
| **Type 1: Ethernet A-D per EVI** | Every PE on the ES, per MAC-VRF | Enables **aliasing**: a remote VTEP may load-balance to *all* PEs on the ES, even PEs that never advertised the host's MAC in Type 2 |

Type 2 routes for client4's MAC now carry the **ESI**, not zeros. A remote leaf resolves "MAC → ESI → {leaf1, leaf2}" and does ECMP across them.

### Designated Forwarder election

In **all-active** mode, both leafs forward known unicast. **BUM traffic coming from the fabric** must be delivered to client4 **once**, not twice. Only the **DF** for that ES (per VLAN/EVI) forwards BUM to the host.

Default election (RFC 7432 "service carving"):

```text
DF = sorted(list of PE IPs on ES)[ VLAN/EVI mod N ]
  PEs = [10.0.0.11, 10.0.0.12], N = 2
  EVI 10 → 10 mod 2 = 0 → DF = 10.0.0.11 (leaf1)
```

RFC 8584 adds **preference-based** and HRW election for deterministic or weighted choices. SR Linux supports both modulo (the default) and preference-based.

### Split horizon: why VXLAN uses *local bias*

The loop to prevent: client4 sends a broadcast via leaf1. leaf1 floods it to leaf2. leaf2 (the DF?) sends it *back down* to client4.

- With **MPLS EVPN**, the ESI label tells the egress PE "this came from your own ES, don't send it back".
- **VXLAN has no ESI label.** RFC 8365 uses **local bias** instead:
    1. The **ingress** PE always floods locally-received BUM to its **own** local ES links, regardless of DF status.
    2. An **egress** PE **never** forwards BUM it received from a VTEP that **shares the ES**. It identifies that VTEP by the **outer source IP**.

```mermaid
sequenceDiagram
  participant H as client4 bond0
  participant L1 as leaf1 (non-DF?)
  participant L2 as leaf2
  participant R as remote VTEP
  H->>L1: ARP broadcast (on lag1)
  L1->>R: VXLAN BUM copy
  L1->>L2: VXLAN BUM copy (src VTEP 10.0.0.11)
  Note over L2: 10.0.0.11 shares ES-client4 → do NOT send to lag1 (local bias)
  L2->>L2: deliver only to non-ES local ports
```

## 3. Lab

### 3.1 Apply

!!! example "Lab: start here"
    ```bash
    cd labs/part-4-multihoming
    sudo containerlab deploy -t topology.clab.yml   # boots with Parts 1-3 already configured
    ```

    Configure this part by hand as shown below, or apply the finished config in one go:

    ```bash
    ../scripts/apply.sh solution
    ```

    `client4`'s bond needs the `bonding` kernel module on the container host: `sudo modprobe bonding`.

The config is **identical on leaf1 and leaf2**:

```text
# LAG with the same LACP identity on both leafs
set / interface ethernet-1/4 ethernet aggregate-id lag1
set / interface lag1 subinterface 0 type bridged
set / interface lag1 lag lag-type lacp
set / interface lag1 lag lacp lacp-mode ACTIVE
set / interface lag1 lag lacp interval FAST
set / interface lag1 lag lacp admin-key 11
set / interface lag1 lag lacp system-id-mac 00:00:00:00:00:11

# The Ethernet Segment
set / system network-instance protocols evpn ethernet-segments bgp-instance 1 ethernet-segment ES-client4 esi 01:00:00:00:00:00:00:00:04:01
set / system network-instance protocols evpn ethernet-segments bgp-instance 1 ethernet-segment ES-client4 multi-homing-mode all-active
set / system network-instance protocols evpn ethernet-segments bgp-instance 1 ethernet-segment ES-client4 interface lag1

# Put the LAG in the tenant L2 segment; allow aliasing to 2 PEs
set / network-instance mac-vrf-10 interface lag1.0
set / network-instance mac-vrf-10 protocols bgp-evpn bgp-instance 1 ecmp 2
```

The host side was built at deploy time (see `client4` in `topology.clab.yml`):

```bash
ip link add bond0 type bond mode 802.3ad lacp_rate fast xmit_hash_policy layer3+4 miimon 100
ip link set eth1 master bond0 ; ip link set eth2 master bond0
ip addr add 10.10.10.4/24 dev bond0
```

### 3.2 Verify LACP from both sides

```bash
docker exec clab-telco-cloud-client4 cat /proc/net/bonding/bond0
```

```text
Bonding Mode: IEEE 802.3ad Dynamic link aggregation
Transmit Hash Policy: layer3+4 (1)
802.3ad info
Active Aggregator Info:
        Aggregator ID: 1
        Number of ports: 2                    ← both legs in ONE aggregator
        Partner Mac Address: 00:00:00:00:00:11 ← the shared system-id
Slave Interface: eth1  ... Aggregator ID: 1
Slave Interface: eth2  ... Aggregator ID: 1
```

!!! failure "Number of ports: 1?"
    If eth1 and eth2 land in **different** aggregator IDs, the leafs are presenting different LACP identities. Compare `system-id-mac` and `admin-key` on both leafs.

```text
A:leaf1# show lag lag1 lacp-state
A:leaf1# show interface lag1
```

### 3.3 Verify the Ethernet Segment and the DF

```text
A:leaf1# show system network-instance ethernet-segments ES-client4 detail
================================================================================
Ethernet Segment
================================================================================
Name                 : ES-client4
Admin State          : enable              Oper State        : up
ESI                  : 01:00:00:00:00:00:00:00:04:01
Multi-homing         : all-active          Oper Multi-homing : all-active
Interfaces           : lag1
ES Activation Timer  : 3 seconds
Next-hops            : 10.0.0.11, 10.0.0.12
DF Election          : default             Oper DF Election  : default
--------------------------------------------------------------------------------
EVI    | DF candidates            | DF
10     | 10.0.0.11, 10.0.0.12     | 10.0.0.11 (this router)
```

### 3.4 Find the new routes

```text
A:leaf1# show network-instance default protocols bgp routes evpn route-type 4 summary
A:leaf1# show network-instance default protocols bgp routes evpn route-type 1 summary
```

You should see:

- **Type 4** from 10.0.0.11 and 10.0.0.12 for ESI `01:00:…:04:01`. Only the ES peers import it.
- **Type 1** per-ES (Ethernet tag `4294967295`, i.e. `MAX-ET`) and per-EVI (tag `0`) from **both** leafs

Now look from a **remote** VTEP. borderleaf1 has no mac-vrf, so use leaf2's view of leaf1, or compare the BGP RIB on a spine:

```text
A:spine1# show network-instance default protocols bgp routes evpn route-type 2 summary
```

client4's MAC appears with **ESI `01:00:…:04:01`**, possibly advertised by only one leaf. Because of the per-EVI Type 1 routes, a remote VTEP still load-balances to **both** leafs (aliasing).

### 3.5 Failure test: mass withdraw

Start a continuous ping from client4 to client3 (inter-subnet, crossing the fabric):

```bash
docker exec clab-telco-cloud-client4 ping -i 0.2 10.20.20.3
```

In another terminal, **shut client4's leg towards leaf1**:

```text
A:leaf1# enter candidate
A:leaf1# set / interface ethernet-1/4 admin-state disable
A:leaf1# commit now
```

What to watch:

| Where | Expected |
|---|---|
| client4 `/proc/net/bonding/bond0` | eth1 `MII Status: down`, and the bond carries on over eth2 |
| leaf1 | Withdraws its **Type 1 per-ES** and **Type 4** for ES-client4 |
| leaf2 | Becomes the **DF** for EVI 10 (the only candidate left) |
| Remote VTEPs | One route withdrawal moves client4's MAC to next hop leaf2 only, whatever the MAC count (mass withdraw) |
| ping | At most a few lost packets |

Re-enable the interface and watch the ES come back. Note the **ES activation timer** (default 3 s), which waits before taking the DF role back to avoid transient BUM duplication.

### 3.6 GARP and split-horizon behavior

```bash
# Send gratuitous ARPs from client4 (what a VNF does after a VIP failover)
docker exec clab-telco-cloud-client4 arping -U -I bond0 -c 3 10.10.10.4

# Watch what reaches client4 on each leg
docker exec clab-telco-cloud-client4 tcpdump -nni eth1 arp &
docker exec clab-telco-cloud-client4 tcpdump -nni eth2 arp &
```

Then send a broadcast from **client1** (ARP for an unused IP):

```bash
docker exec clab-telco-cloud-client1 arping -I eth1 -c 3 10.10.10.99
```

- client4 receives each ARP **once**: only the DF leg delivers BUM from the fabric.
- The GARP from client4 is **not** reflected back to client4 through the other leaf. That is local-bias split horizon.

```bash
../scripts/verify.py --part 4
```

## Check yourself

- [ ] `bond0` shows **one** aggregator with **two** ports
- [ ] `ES-client4` is oper-up on both leafs and you can name the DF for EVI 10
- [ ] You found Type 1 (per-ES and per-EVI) and Type 4 routes, and can say what each is for
- [ ] A single link failure costs at most a few packets, and leaf2 takes over as DF
- [ ] You can explain why VXLAN needs **local bias** while MPLS EVPN uses an ESI label

!!! question "Exercise"
    Switch the DF election to **preference-based**. Give leaf2 a higher preference so it wins EVI 10. Use `?` under `ethernet-segment ES-client4 df-election` to find the knobs. Verify the change in `show system network-instance ethernet-segments ES-client4 detail`.

**Next:** [Part 5 · Multi-VRF Compute & CNF BGP Peering →](part-5-multi-vrf-upf.md)
