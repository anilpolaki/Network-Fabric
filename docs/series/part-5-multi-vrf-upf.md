# Part 5 · Multi-VRF Compute & CNF BGP Peering

**Level:** Intermediate · **Lab:** [`labs/part-5-multi-vrf-upf`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-5-multi-vrf-upf) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - How 5G Core CNFs and VNFs actually attach to the fabric: **VLAN trunks**, Multus, SR-IOV
    - Why each traffic type gets its **own VRF**, and how one server port carries several
    - **L2 attachment vs. L3 attachment**, and when a CNF should **peer BGP** with the leaf
    - How a UPF advertises its **UE address pool** and gets ECMP and fast failover from the fabric
    - How to harden CNF peering: prefix filters, limits and BFD

---

## 1. What a 5G Core node looks like from the leaf

Parts 2-4 treated compute as "a host with one IP". A real Telco Cloud worker node running 5G Core functions looks different:

```mermaid
flowchart LR
  subgraph NODE["Worker node (Kubernetes)"]
    direction TB
    UPF["UPF pod"]
    SMF["SMF pod"]
    UPF -- "net1: N3 (VLAN 101)" --> NIC
    UPF -- "net2: N6 (VLAN 100)" --> NIC
    UPF -- "eth0: cluster network" --> NIC
    SMF -- "net1: N4 (VLAN 102)" --> NIC
    NIC["NIC: SR-IOV VFs / bond<br/>802.1Q trunk"]
  end
  NIC == "trunk: VLAN 100,101,102,200 ..." ==> L1[leaf1]
  NIC == "trunk" ==> L2[leaf2]
```

- **Multus** gives a pod extra interfaces (`net1`, `net2`, …) besides the cluster network (`eth0`). Each one is usually a **VLAN** on an SR-IOV virtual function or a bonded kernel interface.
- The server port to each leaf is an **802.1Q trunk**. Each VLAN lands in a **different network instance** on the leaf.
- 3GPP interfaces and operational planes are kept apart:

| Plane / interface | Typical VRF | Why separate it |
|---|---|---|
| N3 (gNB ↔ UPF, GTP-U) | `n3` / user-plane | Faces the RAN transport. Huge volume. |
| N6 (UPF ↔ data network) | `n6` / internet, or one per APN/DNN | Faces the Internet or enterprise. Strict policy and NAT. |
| N2/N4/SBI (control & signalling) | `signalling` | Low volume, latency-sensitive, must survive user-plane floods |
| OAM / management | `oam` | Reachable by NOC tools only. Never from subscriber networks. |

In this lab, `tenant-a` plays the **user plane** (N6) and a new `oam` VRF is the management plane.

## 2. L2 attachment vs. L3 attachment

| | L2 attachment (Parts 2-4) | **L3 attachment with BGP** (this part) |
|---|---|---|
| Leaf side | MAC-VRF + anycast IRB gateway | Routed subinterface in an ip-vrf + a BGP session |
| Workload side | IP in a shared subnet, default gateway | Point-to-point link per leaf, a BGP speaker in the pod or host |
| How service IPs move | GARP + EVPN MAC mobility | BGP **withdraw / advertise** |
| Typical users | VNFs with VIPs, VRRP-style HA, legacy apps | **UPF** (UE pools), load balancers (MetalLB/Calico), SBC media anchors, DNS/anycast services |
| Multi-leaf redundancy | ESI-LAG (Part 4) | Two independent BGP sessions with **ECMP** (no LAG needed) |

**Why a UPF wants BGP:** each UPF instance serves one or more **UE IP pools**, such as `100.64.0.0/16`. Return traffic from the Internet to a subscriber must reach the instance that owns the pool. If the UPF advertises its pools by BGP:

- The pool **follows the instance**. Scale-out, re-instantiation and moving to another node are just a new BGP advertisement.
- The fabric gets **ECMP** to the UPF over both leafs, and **sub-second failover** with BFD.
- No static routes on the fabric to keep in sync with the 5G Core's IP plan.

## 3. The lab design

```mermaid
flowchart TB
  L1["leaf1 · AS 65011"]
  L2["leaf2 · AS 65012"]
  subgraph UPF["upf1 · FRR · AS 65300"]
    direction TB
    D["default VRF<br/>lo: 10.30.30.1 (N6 address)<br/>lo: 100.64.0.1, UE pool 100.64.0.0/16"]
    O["Linux VRF 'oam'<br/>oam-lo: 10.200.255.1"]
  end
  L1 -- "e1-6.100 ⇄ eth1.100<br/>10.100.1.0/31 · tenant-a" --- D
  L2 -- "e1-6.100 ⇄ eth2.100<br/>10.100.2.0/31 · tenant-a" --- D
  L1 -. "e1-6.200 ⇄ eth1.200<br/>10.200.1.0/31 · oam" .- O
  L2 -. "e1-6.200 ⇄ eth2.200<br/>10.200.2.0/31 · oam" .- O
```

| Item | Value |
|---|---|
| upf1 ASN | `65300`, eBGP to leaf1 (65011) and leaf2 (65012) in **each** VRF |
| VLAN 100 → `tenant-a` | leaf `10.100.<leaf>.0/31`, upf `10.100.<leaf>.1/31` |
| VLAN 200 → `oam` | leaf `10.200.<leaf>.0/31`, upf `10.200.<leaf>.1/31` |
| New ip-vrf `oam` | L3 VNI `10200`, EVI 200, RT `target:65500:200` |
| Advertised by upf1 | `tenant-a`: `10.30.30.1/32`, `100.64.0.0/16`. `oam`: `10.200.255.1/32`. |

upf1 is an FRR container that stands in for the UPF's routing function. Its Linux side was built at deploy time (see `upf1` in `topology.clab.yml`):

```bash
ip link add oam type vrf table 200 && ip link set oam up          # Linux VRF = separate routing table
ip link add link eth1 name eth1.100 type vlan id 100                 # user plane, stays in the default VRF
ip link add link eth1 name eth1.200 type vlan id 200
ip link set eth1.200 master oam                                      # OAM VLAN goes into VRF oam
# ... same for eth2, plus addresses and loopbacks
```

## 4. Lab

### 4.1 Deploy and configure

!!! example "Lab: start here"
    ```bash
    cd labs/part-5-multi-vrf-upf
    sudo containerlab deploy -t topology.clab.yml   # boots with Parts 1-4 already configured
    ```

    Configure leaf1 and leaf2 as shown below, or apply the finished config:

    ```bash
    ../scripts/apply.sh solution
    ```

    The `oam` VRF on upf1 needs the `vrf` kernel module on the container host: `sudo modprobe vrf`.

=== "leaf1: VLAN trunk"

    ```text
    set / interface ethernet-1/6 vlan-tagging true
    set / interface ethernet-1/6 subinterface 100 vlan encap single-tagged vlan-id 100
    set / interface ethernet-1/6 subinterface 100 ipv4 address 10.100.1.0/31
    set / interface ethernet-1/6 subinterface 200 vlan encap single-tagged vlan-id 200
    set / interface ethernet-1/6 subinterface 200 ipv4 address 10.200.1.0/31
    ```

    One physical port, two routed subinterfaces. Each goes into a different network instance.

=== "leaf1: tenant-a + BGP to the UPF"

    ```text
    set / network-instance tenant-a interface ethernet-1/6.100
    set / network-instance tenant-a protocols bgp-evpn bgp-instance 1 ecmp 8
    set / network-instance tenant-a protocols bgp autonomous-system 65011
    set / network-instance tenant-a protocols bgp router-id 10.0.0.11
    set / network-instance tenant-a protocols bgp afi-safi ipv4-unicast admin-state enable
    set / network-instance tenant-a protocols bgp group upf peer-as 65300
    set / network-instance tenant-a protocols bgp group upf export-policy [ all ]
    set / network-instance tenant-a protocols bgp group upf import-policy [ all ]
    set / network-instance tenant-a protocols bgp neighbor 10.100.1.1 peer-group upf
    ```

    `ecmp 8` lets this leaf use **several EVPN next hops** for one prefix. leaf1 needs it to reach the pool via leaf2 too, and the border leaf needs it in Part 6.

=== "leaf1: new oam VRF"

    ```text
    set / tunnel-interface vxlan1 vxlan-interface 200 type routed
    set / tunnel-interface vxlan1 vxlan-interface 200 ingress vni 10200
    set / network-instance oam type ip-vrf
    set / network-instance oam interface ethernet-1/6.200
    set / network-instance oam vxlan-interface vxlan1.200
    set / network-instance oam protocols bgp-evpn bgp-instance 1 evi 200
    set / network-instance oam protocols bgp-vpn bgp-instance 1 route-target export-rt target:65500:200
    set / network-instance oam protocols bgp-vpn bgp-instance 1 route-target import-rt target:65500:200
    set / network-instance oam protocols bgp group upf peer-as 65300
    set / network-instance oam protocols bgp neighbor 10.200.1.1 peer-group upf
    ```

    A second ip-vrf with its **own L3 VNI and RT**. It is isolated from `tenant-a` in the same way mac-vrfs were isolated in Part 2.

=== "upf1: FRR"

    ```text
    router bgp 65300
     no bgp ebgp-requires-policy
     neighbor 10.100.1.0 remote-as 65011
     neighbor 10.100.2.0 remote-as 65012
     address-family ipv4 unicast
      network 10.30.30.1/32
      network 100.64.0.0/16          ! UE pool (backed by a blackhole static)
      maximum-paths 8
    !
    router bgp 65300 vrf oam
     neighbor 10.200.1.0 remote-as 65011
     neighbor 10.200.2.0 remote-as 65012
     address-family ipv4 unicast
      network 10.200.255.1/32
    ```

leaf2 is identical, using `10.100.2.0/31`, `10.200.2.0/31`, AS 65012 and router-id 10.0.0.12.

### 4.2 Verify the BGP sessions, both sides

```text
A:leaf1# show network-instance tenant-a protocols bgp neighbor
A:leaf1# show network-instance oam protocols bgp neighbor
```

```bash
docker exec clab-telco-cloud-upf1 vtysh -c "show bgp summary"
docker exec clab-telco-cloud-upf1 vtysh -c "show bgp vrf oam summary"
```

Each should show **two established sessions** on the UPF (one per leaf) and one per VRF on each leaf.

### 4.3 Follow the UE pool through the fabric

```text
A:leaf1# show network-instance tenant-a route-table ipv4-unicast prefix 100.64.0.0/16
```

leaf1 has the pool from its **direct BGP session** (next hop `10.100.1.1`). It also has an **RT5 route from leaf2**, because leaf2 re-advertised what it learned from upf1 into EVPN:

```text
A:leaf1# show network-instance default protocols bgp routes evpn route-type 5 prefix 100.64.0.0/16 detail
```

Any remote VTEP, such as the border leaf in Part 6, sees the pool **from both leafs**. That is overlay ECMP to a dual-attached CNF.

Now look from the UPF's side. It learned the tenant subnets from **both** leafs and installs them with ECMP:

```bash
docker exec clab-telco-cloud-upf1 ip route show 10.10.10.0/24
#  10.10.10.0/24 nhid 23 proto bgp metric 20
#      nexthop via 10.100.1.0 dev eth1.100 weight 1
#      nexthop via 10.100.2.0 dev eth2.100 weight 1
```

### 4.4 Data plane and VRF isolation

```bash
docker exec clab-telco-cloud-client3 ping -c 3 10.30.30.1     # tenant host → UPF N6 address: works
docker exec clab-telco-cloud-client1 ping -c 2 -W 1 10.200.255.1  # tenant host → UPF OAM: must FAIL
```

```text
A:leaf2# ping network-instance oam 10.200.255.1 -c 3          # from inside the oam VRF: works
```

`client1` uses the same leaf and the same physical cable towards upf1, but `tenant-a` has **no route** to `10.200.255.1`. The VRF boundary holds.

### 4.5 Failure: lose one leg of the UPF

```bash
docker exec clab-telco-cloud-client3 ping -i 0.2 10.30.30.1
```

In another terminal:

```text
A:leaf2# enter candidate
A:leaf2# set / interface ethernet-1/6 admin-state disable
A:leaf2# commit now
```

- upf1's routes drop to a single next hop via leaf1 (`ip route show 10.20.20.0/24`).
- leaf2 withdraws its RT5 for `100.64.0.0/16`. leaf2 itself now reaches the pool **through leaf1, over VXLAN**.
- Without BFD, detection relies on link-down. In this lab that is instant, because the veth goes down. In the real world a **failed path with the link still up** waits for the BGP hold timer (90 s by default). That is why CNF peering always uses **BFD**.

Re-enable the port before you move on.

```bash
../scripts/verify.py --part 5
```

## 5. Hardening CNF peering for production

A CNF is a piece of software run by another team. **Treat its BGP session as an untrusted edge.**

| Control | Why | SR Linux knob (explore with `?`) |
|---|---|---|
| **Import prefix filter** | A misconfigured UPF must not advertise `0.0.0.0/0` or another tenant's subnet | `routing-policy prefix-set` + `policy`, applied as the `import-policy` of group `upf` |
| **Max-prefix limit** | Protect the leaf's FIB from a route leak | `group upf afi-safi ipv4-unicast ipv4-unicast prefix-limit` |
| **Export only what is needed** | The UPF usually needs a default route or a few aggregates, not the full VRF | `export-policy` on group `upf` |
| **BFD** | Sub-second failure detection | `bfd subinterface ethernet-1/6.100` + `group upf failure-detection enable-bfd` |
| **Dynamic peering** | Pods rescheduled to another node get new addresses | `dynamic-neighbors accept match <prefix> peer-group upf` |

!!! question "Exercises"
    1. Replace `import-policy [ all ]` on leaf1's `upf` group with a policy that accepts only `100.64.0.0/10` (mask-length 10 to 32) and `10.30.30.0/24` (/32 only). Test it by adding `network 8.8.8.0/24` (plus a blackhole route) on upf1. It must not appear in `tenant-a`.
    2. Enable BFD on both sides: `neighbor FABRIC bfd` in FRR (and `bfdd=yes` in `upf1/daemons`), plus the SR Linux settings above. Repeat the failure test with `tc qdisc add dev eth2 root netem loss 100%` on upf1, so the link stays up while the path dies.
    3. Add a `signalling` VRF on VLAN 300, with VNI 10300 and RT `target:65500:300`.

## Check yourself

- [ ] upf1 has two established sessions in its default VRF and two in VRF `oam`
- [ ] leaf1 sees `100.64.0.0/16` both from upf1 directly and as an RT5 from leaf2
- [ ] upf1 has ECMP routes to the tenant subnets through both leafs
- [ ] client1 **cannot** reach `10.200.255.1`, while the `oam` VRF can
- [ ] You can explain when to attach a CNF at L2 (IRB/ESI) and when at L3 (BGP)

**Next:** [Part 6 · North-South Breakout: Border Leaf to DCGW →](part-6-north-south.md)
