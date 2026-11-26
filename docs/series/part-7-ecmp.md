# Part 7 · Underlay/Overlay ECMP Hashing

**Level:** Advanced · **Lab:** [`labs/part-7-ecmp`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-7-ecmp) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - How a VTEP creates **entropy** in the VXLAN outer **UDP source port**
    - The ECMP decisions a packet meets, from host bond through leaf and spine to the DCGW
    - **Hash polarization**: what it is, how to catch it, and how to avoid it
    - How overlay ECMP spreads traffic to a CNF attached to two leafs
    - How to validate load-sharing behavior while links fail

---

## 1. Where load balancing happens

One flow from `client4` towards `ext1` meets up to **five** independent hash decisions:

```mermaid
flowchart LR
  H["client4 bond0<br/>① xmit_hash_policy<br/>layer3+4"] -->|eth1 or eth2| L["leaf1 / leaf2<br/>② overlay ECMP<br/>(EVPN next-hops)<br/>③ underlay ECMP<br/>(spine1 vs spine2)"]
  L --> S["spine<br/>(1 path to BL)"] --> BL["borderleaf1<br/>④ underlay ECMP<br/>(2 links to dcgw1)"]
  BL --> G["dcgw1<br/>⑤ WAN ECMP"]
```

| # | Who hashes | On which fields |
|---|---|---|
| ① | Linux bond | Inner 5-tuple (`layer3+4`) |
| ② | Ingress VTEP: **overlay** ECMP | Picks a remote VTEP when a prefix or ES has several (aliasing, RT5 with `ecmp`) |
| ③ | Ingress VTEP: **underlay** ECMP | Picks a spine for the outer packet, hashing on the **outer** header |
| ④ | Border leaf / spines | **Outer** header only. They never look inside VXLAN. |
| ⑤ | DCGW / WAN | Outer or inner, depending on the encapsulation |

## 2. Entropy in the outer UDP source port

Spines hash on the **outer** headers. Between two VTEPs, the outer IP pair is *constant* (`10.0.0.11 → 10.0.0.12`), the protocol is UDP and the destination port is always 4789. Without help, **every** flow between two leafs would hash to the same spine.

RFC 7348 §5 (and RFC 8365) fixes this: the ingress VTEP **sets the outer UDP source port from a hash of the inner frame**, typically the inner L2/L3/L4 headers, within the range 49152–65535.

```text
inner 10.10.10.1:40001 → 10.10.10.2:5201   ──hash──▶ outer UDP sport 52114 ─▶ spine1
inner 10.10.10.1:40002 → 10.10.10.2:5201   ──hash──▶ outer UDP sport 61807 ─▶ spine2
inner 10.10.10.1:40003 → 10.10.10.2:5201   ──hash──▶ outer UDP sport 50330 ─▶ spine1
```

So **inner** flow diversity becomes **outer** port diversity, and the underlay can spread the load. That gives two practical rules:

- **One elephant flow stays on one path.** A single TCP stream never uses both spines. That is by design, to avoid reordering.
- **Few flows means poor balance.** A pair of UPFs exchanging one GTP-U tunnel per peer can look like a handful of elephants. GTP-U-aware hashing (on TEID) on NICs and DCGWs helps there.

## 3. Hash polarization

**Polarization** happens when consecutive tiers use the **same hash function with the same inputs and seed**:

```text
Tier 1 (leaf):  hash(flow) mod 2 = 0  → spine1
Tier 2 (spine): hash(flow) mod 2 = 0  → link A    ← every flow that reached spine1 had result 0
                                                     → link B to the next tier gets NOTHING
```

Every flow arriving at the second tier has *already* been sorted by the same hash, so the second tier's choice is fully correlated with the first. In this topology, the place to watch is **borderleaf1 → dcgw1**: two equal-cost links sitting behind the spine tier.

How to avoid it:

- **Per-device hash seed** (a different seed on each tier or node). This is the standard fix.
- Include **different fields** at different tiers, e.g. add the outer UDP sport on spines.
- **Non-power-of-two** fan-outs, resilient/consistent hashing on some platforms
- On the WAN side, **entropy labels** (MPLS) or the **flow label** (SRv6/IPv6)

!!! warning "Virtual lab vs. hardware"
    The containerized SR Linux uses a software datapath. Its hashing is not guaranteed to match the ASIC behavior of a 7220/7250 platform. Treat this lab as a way to learn **how to measure** distribution, and validate real hash behavior on the target hardware.

## 4. Lab

### 4.1 Deploy

!!! example "Lab: start here"
    ```bash
    cd labs/part-7-ecmp
    sudo containerlab deploy -t topology.clab.yml   # boots with Parts 1-6 already configured
    ```

    **This part adds no configuration.** Everything it measures is already enabled:

    | Knob | Enabled in |
    |---|---|
    | Underlay ECMP, `multipath maximum-paths 64` | Part 1 |
    | MAC-VRF aliasing, `bgp-evpn ... ecmp 2` | Part 4 |
    | IP-VRF ECMP for RT5 routes, `tenant-a ... bgp-evpn ... ecmp 8` | Parts 5 (leafs) and 6 (border leaf) |

Check the hash knobs your platform exposes (read-only):

```text
A:leaf1# info from state / system load-balancing
A:leaf1# tree / system load-balancing
```

### 4.2 Baseline counters

Take a snapshot of the uplink counters on leaf1:

```text
A:leaf1# info from state / interface ethernet-1/{1,2} statistics out-octets
```

Or from the host, for a quick script:

```bash
for i in 1 2; do
  docker exec clab-telco-cloud-leaf1 sr_cli "info from state / interface ethernet-1/$i statistics out-octets"
done
```

### 4.3 Single flow vs. many flows

=== "1 flow"

    ```bash
    docker exec -d clab-telco-cloud-client2 iperf3 -s -1
    docker exec clab-telco-cloud-client1 iperf3 -c 10.10.10.2 -P 1 -t 15 -b 20M
    ```

    Expect almost all of the delta on **one** uplink, `ethernet-1/1` or `ethernet-1/2`.

=== "16 flows"

    ```bash
    docker exec -d clab-telco-cloud-client2 iperf3 -s -1
    docker exec clab-telco-cloud-client1 iperf3 -c 10.10.10.2 -P 16 -t 15 -b 5M
    ```

    Expect the delta to be **split** across both uplinks, roughly but not exactly 50/50.

=== "Scripted"

    ```bash
    ../scripts/flows.sh 10.10.10.2 16 20    # client1 + client4 → client2
    ```

    client4 adds hash ① (bond). Check `ip -s link show eth1` / `eth2` inside client4 as well.

Verify the entropy on the wire:

```bash
sudo ip netns exec clab-telco-cloud-leaf1 tcpdump -nni e1-1 -c 50 udp port 4789 2>/dev/null \
  | awk '{print $3}' | sort | uniq -c | sort -rn | head
```

Each distinct `10.0.0.11.<port>` is a different outer source port, i.e. a different inner flow.

### 4.4 Scapy: controlled entropy

iperf3 picks ephemeral ports for you. With Scapy you choose exactly *N* flows:

```bash
docker cp ../scripts/scapy_flows.py clab-telco-cloud-client1:/tmp/
docker exec -it clab-telco-cloud-client1 sh -c "apk add --no-cache py3-scapy >/dev/null && python3 /tmp/scapy_flows.py 10.10.10.2 --flows 64"
```

Repeat with `--flows 2`, `8` and `64`, and plot the split between `ethernet-1/1` and `ethernet-1/2`. Few flows give lumpy distribution. Many flows converge towards an even split.

### 4.5 Catching polarization at the border leaf

Generate many North-South flows, then compare borderleaf1's two links towards dcgw1:

```bash
docker exec -d clab-telco-cloud-ext1 iperf3 -s -1
docker exec clab-telco-cloud-client1 iperf3 -c 192.0.2.10 -P 32 -t 15 -b 2M
```

```text
A:borderleaf1# info from state / interface ethernet-1/{3,4,5} statistics out-octets
```

!!! question "What do you see, and why?"
    The tenant traffic goes over **`ethernet-1/5`**, the Option A VRF link, *not* the two underlay links `e1-3/e1-4`. The underlay ECMP pair carries only `default`-VRF traffic, such as loopback pings.

    To exercise those two links with ECMP, generate many **underlay** flows, e.g. `ping network-instance default 10.0.0.21` with different sources, or run the overlay over them (a DCGW in the EVPN model). Real designs often run *several* VRF handoff links and must balance them too.

### 4.6 Overlay ECMP to a dual-attached CNF

`upf1` advertises its UE pool `100.64.0.0/16` to **both** leaf1 and leaf2 (Part 5). The border leaf therefore has **two EVPN next hops** for the pool. That is decision ② in the diagram, made at the border leaf on the *inner* destination:

```text
A:borderleaf1# show network-instance tenant-a route-table ipv4-unicast prefix 100.64.0.0/16
```

Send traffic from "the Internet" to many UE addresses:

```bash
docker cp ../scripts/scapy_flows.py clab-telco-cloud-ext1:/tmp/
docker exec -it clab-telco-cloud-ext1 sh -c "apk add --no-cache py3-scapy >/dev/null && python3 /tmp/scapy_flows.py 100.64.0.0/16 --flows 256 --vary dst"
```

The UE addresses are blackholed on upf1, so the packets are dropped *after* the point where we measure. Compare the two leafs' links to the UPF:

```text
A:leaf1# info from state / interface ethernet-1/6 statistics out-octets
A:leaf2# info from state / interface ethernet-1/6 statistics out-octets
```

Both leafs should carry part of the load. Now shut one leg (`ethernet-1/6` on leaf1) and repeat. The pool's route on borderleaf1 drops to one next hop and all traffic moves to leaf2. This is the North-South resilience the UPF relies on.

### 4.7 Failure validation

Re-run the multi-flow test while failing a spine:

```bash
../scripts/flows.sh 10.10.10.2 16 30 &
echo "set / interface ethernet-1/1 admin-state disable" | docker exec -i clab-telco-cloud-spine1 sr_cli -ed --post "commit now"
# ... observe ...
echo "set / interface ethernet-1/1 admin-state enable"  | docker exec -i clab-telco-cloud-spine1 sr_cli -ed --post "commit now"
```

Check:

- iperf3 retransmits (`Retr` column): only flows hashed onto the failed path should suffer.
- leaf1's route to `10.0.0.12/32` drops to one next hop, then comes back to two.
- When the link returns, flows **rehash**. Some move back to spine1. This is why platforms offer *resilient hashing*.

!!! tip "Measure, don't eyeball"
    Reading counters by hand works for one test. [Part 8](part-8-automation.md) turns these checks into automated gNMI validation that you can run before and after every change.

## Check yourself

- [ ] You can explain why spines need the outer UDP source port to balance VXLAN
- [ ] A single iperf3 flow stays on one uplink, and 16 flows spread across both
- [ ] You can define hash polarization and name two mitigations
- [ ] A spine link failure affects only the flows hashed onto it
- [ ] Traffic to the UE pool splits across leaf1 and leaf2, and fails over to one leaf
- [ ] `../scripts/verify.py --part 7` passes

---

**Next:** [Part 8 · Automated Fabric Validation with gNMI →](part-8-automation.md)
