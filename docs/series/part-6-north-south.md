# Part 6 · North-South Breakout: Border Leaf to DCGW

**Level:** Advanced · **Lab:** [`labs/part-6-north-south`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-6-north-south) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - The handoff options at the fabric edge: **VRF-lite (Option A)**, **EVPN-to-MPLS/SRv6 stitching** and **integrated DCGW**
    - **Route leaking** and **VRF stitching**, and how to avoid **trombone routing** on the North-South path
    - A **packet-encapsulation walk** from compute to leaf, spine, border leaf and DCGW
    - How to configure and trace a VRF handoff between `borderleaf1` and `dcgw1`

---

## 1. Why North-South is *the* Telco Cloud problem

In an enterprise DC, North-South is "users reaching the web tier". In a Telco Cloud it is the **user plane itself**:

```mermaid
flowchart LR
  RAN["gNB / RAN"] -->|N3 GTP-U| DCGW
  DCGW --> BL[Border Leaf] --> UPF["UPF (CNF on leaf1/leaf2)"]
  UPF --> BL2[Border Leaf] --> DCGW2[DCGW] -->|N6| INET["Internet / DN"]
```

Every subscriber packet crosses the fabric edge **twice**: in on N3, out on N6. The border leaf and DCGW must:

- Keep **service VRFs separate** end to end: N3, N6/Gi, OAM, signalling, roaming
- Deliver traffic to **the exact leaf** where the UPF instance runs. Every extra fabric hop costs latency at line rate.
- Carry the **UE address pools** that UPFs advertise into the fabric by BGP ([Part 5](part-5-multi-vrf-upf.md)) out to the WAN, and nothing the WAN shouldn't see
- Converge fast when a UPF instance or leaf fails

## 2. Handoff options at the Border Leaf

| Option | How it works | Pros | Cons |
|---|---|---|---|
| **A: VRF-lite** *(this lab)* | One VLAN or subinterface **per VRF** between border leaf and DCGW, with eBGP (or static routing) inside each VRF | Simple and vendor-neutral. Clear demarcation, and policy is easy to apply per VRF. | One subinterface and BGP session per VRF. Doesn't scale to hundreds of VRFs. |
| **EVPN-VXLAN to the DCGW** | The DCGW joins the fabric's EVPN overlay (RT5) and **stitches** each ip-vrf to an MPLS / SR-MPLS / SRv6 L3VPN on the WAN side | No per-VRF links. One BGP session carries every VRF. | The DCGW must support EVPN-VXLAN, re-origination and stitching (RFC 9014 / RFC 9136 GW procedures) |
| **Integrated: Border Leaf = DCGW** | One box does VXLAN on the fabric side and MPLS/SRv6 on the WAN side | Fewer boxes and hops | Mixes fabric and WAN scale domains, so failures have a larger blast radius |
| **Option B/C-style inter-AS** | MP-BGP VPNv4/EVPN exchange with next-hop handling between border leaf and DCGW | Scales to many VRFs | Operationally complex. Needs label/VNI translation. |

!!! info "VXLAN to MPLS / SRv6 at the DCGW"
    In the stitching model, the DCGW **terminates** the VXLAN tunnel and does a lookup in the tenant VRF. It then **re-originates** the route as a VPN-IPv4 (MPLS label or SRv6 SID) towards the WAN, with RT rewriting where needed. The data plane changes encapsulation: `[outer IP | UDP | VXLAN VNI 10100 | inner IP]` → `[MPLS transport | VPN label | inner IP]` or `[outer IPv6, DA = SRv6 End.DT4 SID | inner IP]`.

This lab builds **Option A**. It lets you see each moving part separately. The DCGW here is an SR Linux node with an `internet` VRF.

## 3. Route leaking, VRF stitching and trombones

### VRF stitching vs. route leaking

- **VRF stitching**: the *same* tenant VRF is joined across two domains, e.g. `tenant-a` in the fabric ↔ `tenant-a` VPN on the WAN. Routes keep their VRF. This is what Option A does at the border leaf.
- **Route leaking**: routes are copied *between different VRFs*, e.g. a shared-services or Internet VRF leaked into tenant VRFs. Use import/export RT tricks or policy, and do it at **one** well-defined place, usually the DCGW or a firewall, never casually on every leaf.

In this lab `tenant-a` (fabric) is stitched to `internet` (dcgw1). That is effectively a leak into the Internet VRF, done at the DCGW, which is where policy should sit.

### Trombone routing

Two common causes of sub-optimal **trombone** paths on North-South traffic:

1. **Subnet-only advertisement to the DCGW**, when the same subnet exists on many leafs. The border leaf learns `10.10.10.0/24` from leaf1 *and* leaf2 and ECMPs between them. Traffic for a host on leaf1 that lands on leaf2 must be **re-routed or bridged back across the fabric**.
    *Fix:* advertise **host /32s** inside the fabric (Part 3: `host-route populate dynamic`) so the border leaf picks the exact leaf. You can still **summarize** towards the DCGW.
2. **Asymmetric edge paths**: traffic enters via border-leaf A but returns via border-leaf B, so stateful firewalls or CGNAT see half a flow.
    *Fix:* consistent BGP policy (local-pref/MED), or deliberately symmetric hashing at the DCGW.

```mermaid
flowchart LR
  DCGW --> BL[borderleaf1]
  BL -- "/24 only: ECMP to leaf1 or leaf2" --> L2[leaf2]
  L2 -. "trombone back" .-> L1[leaf1]
  L1 --> H[client1 10.10.10.1]
  BL == "/32 route: direct" ==> L1
```

## 4. Lab

### 4.1 Apply

!!! example "Lab: start here"
    ```bash
    cd labs/part-6-north-south
    sudo containerlab deploy -t topology.clab.yml   # boots with Parts 1-5 already configured
    ```

    Configure this part by hand as shown below, or apply the finished config in one go:

    ```bash
    ../scripts/apply.sh solution
    ```

=== "borderleaf1"

    ```text
    # Join tenant-a in the fabric (same L3 VNI / RT as the leafs)
    set / tunnel-interface vxlan1 vxlan-interface 100 type routed
    set / tunnel-interface vxlan1 vxlan-interface 100 ingress vni 10100
    set / network-instance tenant-a type ip-vrf
    set / network-instance tenant-a vxlan-interface vxlan1.100
    set / network-instance tenant-a protocols bgp-evpn bgp-instance 1 evi 100
    set / network-instance tenant-a protocols bgp-vpn bgp-instance 1 route-target import-rt target:65500:100

    # Option A handoff link, inside tenant-a
    set / interface ethernet-1/5 subinterface 0 ipv4 address 10.255.0.0/31
    set / network-instance tenant-a interface ethernet-1/5.0

    # Load-balance across leafs that advertise the same prefix (e.g. the UPF's UE pool)
    set / network-instance tenant-a protocols bgp-evpn bgp-instance 1 ecmp 8

    # PE-CE eBGP in the VRF
    set / network-instance tenant-a protocols bgp autonomous-system 65013
    set / network-instance tenant-a protocols bgp group dcgw peer-as 65200
    set / network-instance tenant-a protocols bgp neighbor 10.255.0.1 peer-group dcgw
    ```

=== "dcgw1"

    ```text
    set / interface ethernet-1/3 subinterface 0 ipv4 address 10.255.0.1/31
    set / interface ethernet-1/4 subinterface 0 ipv4 address 192.0.2.1/24
    set / network-instance internet type ip-vrf
    set / network-instance internet interface ethernet-1/3.0
    set / network-instance internet interface ethernet-1/4.0
    set / network-instance internet protocols bgp autonomous-system 65200
    set / network-instance internet protocols bgp group fabric peer-as 65013
    set / network-instance internet protocols bgp neighbor 10.255.0.0 peer-group fabric
    ```

    `ext1` (`192.0.2.10`) stands in for the Internet / N6 data network.

!!! note "Where the routes flow"
    - **Into the fabric:** dcgw1 advertises `192.0.2.0/24` by eBGP. borderleaf1 installs it in `tenant-a` and **re-advertises it as an EVPN RT5** with L3 VNI 10100. leaf1 and leaf2 learn it.
    - **Out to the DCGW:** borderleaf1 learns `10.10.10.0/24`, `10.20.20.0/24`, the /32s and upf1's **UE pool `100.64.0.0/16`** as RT5 routes, and exports them to dcgw1 by eBGP.

### 4.2 Verify the control plane

```text
A:borderleaf1# show network-instance tenant-a protocols bgp neighbor
A:borderleaf1# show network-instance tenant-a route-table ipv4-unicast summary
```

| Prefix | Type on borderleaf1 | Next hop |
|---|---|---|
| `10.10.10.0/24` | bgp-evpn | 10.0.0.11 **and** 10.0.0.12 (ECMP via `ecmp 8`) |
| `10.10.10.1/32` | bgp-evpn | 10.0.0.11 only, via the host route (no trombone) |
| `10.20.20.3/32` | bgp-evpn | 10.0.0.12 only |
| `100.64.0.0/16` | bgp-evpn | 10.0.0.11 **and** 10.0.0.12: upf1 is attached to both leafs (Part 5) |
| `192.0.2.0/24` | bgp | 10.255.0.1 (dcgw1) |

```text
A:dcgw1# show network-instance internet route-table ipv4-unicast summary
A:leaf1# show network-instance tenant-a route-table ipv4-unicast prefix 192.0.2.0/24
```

On leaf1 the external prefix points to **VTEP 10.0.0.13**, the border leaf.

### 4.3 Verify the data plane

```bash
docker exec clab-telco-cloud-ext1 ping -c 3 10.10.10.1      # Internet → VNF on leaf1
docker exec clab-telco-cloud-ext1 ping -c 3 10.20.20.3      # Internet → VNF on leaf2
docker exec clab-telco-cloud-ext1 ping -c 3 100.64.0.1      # Internet → UE pool on upf1 (N6 path)
docker exec clab-telco-cloud-ext1 traceroute -n 10.20.20.3
#  1  192.0.2.1      dcgw1
#  2  10.255.0.0     borderleaf1  (tenant-a)
#  3  10.20.20.254   leaf2 anycast GW
#  4  10.20.20.3
```

### 4.4 The North-South encapsulation walk

Trace one packet from `ext1 → client3` (`192.0.2.10 → 10.20.20.3`):

| # | Segment | Encapsulation on the wire | Lookup done |
|---|---|---|---|
| 1 | ext1 → dcgw1 `e1-4` | `Eth ⟩ IP 192.0.2.10→10.20.20.3` | dcgw1: `internet` VRF, next hop 10.255.0.0 |
| 2 | dcgw1 `e1-3` → borderleaf1 `e1-5` | `Eth ⟩ IP …` (plain IP, Option A) | borderleaf1: `tenant-a`, matches `10.20.20.3/32` → VTEP 10.0.0.12, VNI 10100 |
| 3 | borderleaf1 → spine1/2 | `Eth ⟩ IP 10.0.0.13→10.0.0.12 ⟩ UDP sport=hash dport=4789 ⟩ VXLAN 10100 ⟩ Eth(BL-MAC→leaf2-RMAC) ⟩ IP 192.0.2.10→10.20.20.3` | spine: `default` VRF, routes on the **outer** IP only |
| 4 | spine → leaf2 | same as 3 | leaf2: VNI 10100 → `tenant-a`, `10.20.20.3` via irb0.20 → ARP → mac-vrf-20 |
| 5 | leaf2 `e1-5` → client3 | `Eth(anycast-MAC→client3) ⟩ IP …` | delivered |

Capture steps 2 and 3:

```bash
sudo ip netns exec clab-telco-cloud-borderleaf1 tcpdump -nne -i e1-5 icmp -c 2
sudo ip netns exec clab-telco-cloud-borderleaf1 tcpdump -nne -i e1-1 udp port 4789 -c 2
```

### 4.5 Trombone experiment

1. On **leaf2**, remove host-route population for `irb0.10`:

    ```text
    A:leaf2# enter candidate
    A:leaf2# delete / interface irb0 subinterface 10 ipv4 arp host-route
    A:leaf2# commit now
    ```

2. On borderleaf1, `10.10.10.2/32` disappears. Traffic for client2 now follows `10.10.10.0/24`, which has next hops **leaf1 and leaf2** (ECMP via `ecmp 8`).
3. Some flows to client2 now go to **leaf1**. leaf1 must bridge them over VNI 10010 to leaf2, so they cross the fabric twice. Confirm with interface counters, or `tcpdump` on leaf1 `e1-1/e1-2`.
4. Put it back: `set / interface irb0 subinterface 10 ipv4 arp host-route populate dynamic`.

```bash
../scripts/verify.py --part 6
```

## 5. Production notes

- **Don't export everything to the DCGW.** Replace `export-policy [ all ]` on the border leaf with a policy that sends tenant **aggregates** (and only the host routes you need) and drops the `/31` link and fabric infrastructure.
- **Two border leafs and two DCGWs** is the norm. Use **BFD** on the PE-CE sessions, and consistent local-pref so return traffic is symmetric through stateful NFs.
- Watch the **MTU** at the handoff: VXLAN adds 50 bytes inside the fabric, and MPLS/SRv6 adds its own overhead on the WAN side.

## Check yourself

- [ ] borderleaf1 `tenant-a` has an established eBGP session to dcgw1
- [ ] dcgw1 knows `10.10.10.0/24`, `10.20.20.0/24` and `100.64.0.0/16`, and leaf1 knows `192.0.2.0/24` via VTEP 10.0.0.13
- [ ] ext1 reaches the UE pool address `100.64.0.1` on upf1
- [ ] ext1 reaches client1 and client3, and you can name the VNI on each fabric hop
- [ ] You reproduced the trombone by removing host routes, and fixed it
- [ ] You can compare Option A with the EVPN-to-MPLS/SRv6 stitching model

**Next:** [Part 7 · Underlay/Overlay ECMP Hashing →](part-7-ecmp.md)
