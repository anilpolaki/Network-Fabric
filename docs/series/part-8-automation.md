# Part 8 · Automated Fabric Validation with gNMI

**Level:** Advanced · **Lab:** [`labs/part-8-automation`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-8-automation) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - Why Telco operators validate the fabric **against intent** instead of running ad-hoc show commands
    - **gNMI** basics: Get, Set, Subscribe, paths and encodings, using `gnmic` on SR Linux
    - How to write the **intent** for the fabric from this series and check it automatically
    - How to run **pre/post change checks** and stream telemetry for continuous validation

---

## 1. From "show commands" to intent

By now the lab has about 30 BGP sessions in four network instances, an Ethernet Segment, two VRF handoffs and a CNF with ECMP. Checking all of that by hand after every change doesn't work, and in a Telco Cloud **every maintenance window** needs proof that service was restored.

The pattern:

```mermaid
flowchart LR
  I["Intent<br/>(expectations.json)"] --> V{"Validator"}
  S["Live state<br/>(gNMI Get / Subscribe)"] --> V
  V -->|match| OK["PASS: change can proceed"]
  V -->|drift| NOK["FAIL: list exactly what differs"]
```

- **Intent** is *what should be true*: "leaf1 has 4 established sessions in `default`, `ES-client4` is up, and `tenant-a` has `100.64.0.0/16`."
- **State** comes from the devices over a **model-driven API**, not screen-scraping.
- The validator reports **differences**, and you run it **before and after** every change.

The series already used a simple form of this: `verify.py` greps CLI output through `docker exec`. That works in a lab, but it breaks whenever output formats change. gNMI gives you structured data keyed by YANG paths.

## 2. gNMI in five minutes

| RPC | Does | Example use |
|---|---|---|
| **Capabilities** | Lists the models and encodings supported | First connectivity check |
| **Get** | Reads config or state at a path, once | Validation snapshots |
| **Set** | Changes config (update / replace / delete) | Automated provisioning |
| **Subscribe** | Streams updates: `sample` every N seconds, or `on-change` | Telemetry, event-driven checks |

The paths are the same YANG paths you have used in the SR Linux CLI since Part 0:

```text
CLI:   info from state network-instance default protocols bgp neighbor * session-state
gNMI:  /network-instance[name=default]/protocols/bgp/neighbor[peer-address=*]/session-state
```

Containerlab's SR Linux nodes expose gNMI on **port 57400**, with TLS, user `admin` and password `NokiaSrl1!`.

## 3. Lab

### 3.1 Deploy

!!! example "Lab: start here"
    ```bash
    cd labs/part-8-automation
    sudo containerlab deploy -t topology.clab.yml   # boots with the complete fabric (Parts 1-6)
    ```

    This part adds **no device configuration**. You add automation.

Install `gnmic` (already present in the Codespace):

```bash
bash -c "$(curl -sL https://get-gnmic.openconfig.net)"
alias g='gnmic -u admin -p NokiaSrl1! --skip-verify -e json_ietf'
```

### 3.2 First requests

```bash
g -a clab-telco-cloud-leaf1 capabilities | head

# All BGP session states on leaf1, in every network instance
g -a clab-telco-cloud-leaf1 get \
  --path "/network-instance[name=*]/protocols/bgp/neighbor[peer-address=*]/session-state" \
  --format flat
```

```text
network-instance[name=default]/protocols/bgp/neighbor[peer-address=10.0.0.1]/session-state: established
network-instance[name=default]/protocols/bgp/neighbor[peer-address=10.0.0.2]/session-state: established
network-instance[name=default]/protocols/bgp/neighbor[peer-address=fe80::...%ethernet-1/1.0]/session-state: established
network-instance[name=oam]/protocols/bgp/neighbor[peer-address=10.200.1.1]/session-state: established
network-instance[name=tenant-a]/protocols/bgp/neighbor[peer-address=10.100.1.1]/session-state: established
...
```

Query several nodes at once by repeating `-a`:

```bash
g -a clab-telco-cloud-leaf1 -a clab-telco-cloud-leaf2 get --format flat \
  --path "/system/network-instance/protocols/evpn/ethernet-segments/bgp-instance[id=1]/ethernet-segment[name=*]/oper-state"
```

### 3.3 Streaming: watch a failure happen

Terminal 1: subscribe to BGP session state **on change**:

```bash
g -a clab-telco-cloud-leaf1 subscribe --stream-mode on-change \
  --path "/network-instance[name=*]/protocols/bgp/neighbor[peer-address=*]/session-state"
```

Terminal 2: break and repair something (the UPF leg from Part 5):

```bash
echo "set / interface ethernet-1/6 admin-state disable" | docker exec -i clab-telco-cloud-leaf1 sr_cli -ed --post "commit now"
echo "set / interface ethernet-1/6 admin-state enable"  | docker exec -i clab-telco-cloud-leaf1 sr_cli -ed --post "commit now"
```

Terminal 1 prints an update the moment the `tenant-a` and `oam` sessions to upf1 leave and re-enter `established`. You didn't poll anything.

Sampled counters, which give you the ECMP balance of Part 7 continuously:

```bash
g -a clab-telco-cloud-leaf1 subscribe --stream-mode sample --sample-interval 5s \
  --path "/interface[name=ethernet-1/{1,2}]/statistics/out-octets"
```

!!! tip
    If your gnmic version rejects the `{1,2}` range in the path, repeat `--path` once for each interface.

### 3.4 Intent-based validation

[`labs/scripts/expectations.json`](https://github.com/anilpolaki/Network-Fabric/blob/main/labs/scripts/expectations.json) describes the finished fabric:

```json
"leaf1": {
  "bgp_established": {"default": 4, "tenant-a": 1, "oam": 1},
  "interfaces_up": ["ethernet-1/1", "ethernet-1/2", "ethernet-1/3", "ethernet-1/4", "ethernet-1/6", "lag1", "irb0"],
  "ethernet_segments_up": ["ES-client4"],
  "routes": {
    "default":  ["10.0.0.12/32", "10.0.0.13/32", "10.0.0.21/32"],
    "tenant-a": ["10.10.10.0/24", "10.20.20.0/24", "100.64.0.0/16", "192.0.2.0/24"],
    "oam":      ["10.200.255.1/32"]
  }
}
```

[`labs/scripts/gnmi_validate.py`](https://github.com/anilpolaki/Network-Fabric/blob/main/labs/scripts/gnmi_validate.py) reads it, makes one gNMI Get per check type, and compares:

```bash
../scripts/gnmi_validate.py          # failures only + summary
../scripts/gnmi_validate.py -v       # every check
../scripts/gnmi_validate.py --node borderleaf1 -v
```

```text
spine1
spine2
leaf1
leaf2
borderleaf1
dcgw1
67/67 checks passed
```

!!! note "No local gnmic?"
    The validator falls back to running the `gnmic` container on the lab's management network, so Docker is the only requirement.

### 3.5 Pre/post change check

The workflow that matters in a maintenance window:

```bash
../scripts/gnmi_validate.py                       # PRE:  must be clean before you touch anything

# CHANGE: simulate maintenance on leaf2 (drain the compute ports)
echo "set / interface lag1 admin-state disable" | docker exec -i clab-telco-cloud-leaf2 sr_cli -ed --post "commit now"

../scripts/gnmi_validate.py                       # DURING: see exactly what is degraded
```

```text
  [FAIL] leaf2: interface lag1 oper-state up (got down)
  [FAIL] leaf2: ethernet-segment ES-client4 up (got down)
65/67 checks passed
```

The output lists only the expected degradation and nothing else. That **is** the evidence for the change record. Roll back and confirm that everything passes again:

```bash
echo "set / interface lag1 admin-state enable" | docker exec -i clab-telco-cloud-leaf2 sr_cli -ed --post "commit now"
../scripts/gnmi_validate.py                       # POST: must match PRE
```

### 3.6 Add the data plane

The control plane can be healthy while traffic is not. Combine both kinds of check:

```bash
../scripts/verify.py --part 8      # ping matrix across VRFs + North-South, then runs gnmi_validate.py
```

## 4. Taking it to production

| Layer | What to assert | gNMI source |
|---|---|---|
| Underlay | All fabric sessions established. Every loopback has the **expected number of ECMP next hops**. | `bgp/neighbor/session-state`, `route-table/.../next-hop-group` |
| Overlay | EVPN sessions to every RR. RT3 count = VTEPs per VNI. ES up, with the expected DF. | BGP RIB, `ethernet-segments` state |
| Tenant | Expected prefixes in each ip-vrf, **and no unexpected ones** (leak detection) | `network-instance[name=*]/route-table` |
| CNF edge | Sessions to every UPF/LB, received-prefix count within limits | `bgp/neighbor/afi-safi/received-routes` |
| Data plane | Probe matrix per VRF, including North-South | Synthetic probes, such as this lab's clients |
| Balance | Max/min uplink utilization ratio below a threshold (e.g. 1.5) | Sampled `statistics/out-octets` |

!!! tip "Where to go next"
    - **Generate intent instead of writing it.** Build `expectations.json` from the same source of truth that generates the configs. `labs/build.py` already knows which nodes and parts exist.
    - **Run checks in CI.** Deploy the lab in a pipeline, apply a proposed config change, run `gnmi_validate.py`, then destroy the lab. Only merge if it passes.
    - **Stream to Prometheus/Grafana.** `gnmic` has a `prometheus` output. See the [gnmic docs](https://gnmic.openconfig.net/) and the SR Linux telemetry examples in [srl-labs](https://github.com/srl-labs) for a ready-made stack.

!!! question "Exercises"
    1. Extend `gnmi_validate.py` to check that `10.0.0.12/32` on leaf1 has **two** next hops. Hint: follow `next-hop-group` from the route to `/network-instance[name=default]/route-table/next-hop-group[index=*]/next-hop`.
    2. Add **negative intent**: `tenant-a` must **not** contain `10.200.255.1/32`. That automates the VRF isolation test from Part 5.
    3. Use `gnmic set` to apply Part 5's `oam` VRF config to a third leaf. Compare that with `apply.sh`.

## Check yourself

- [ ] You can run gNMI Get and Subscribe against SR Linux with `gnmic`
- [ ] You saw a BGP session change state through an on-change subscription
- [ ] `gnmi_validate.py` passes on the finished lab, and reports exactly the expected failures during a change
- [ ] You can explain why intent-based validation beats screen-scraping `show` output

---

**Series complete.** You built a Telco Cloud fabric, from an unnumbered eBGP underlay through EVPN L2/L3 services, active-active multihoming, multi-VRF CNF peering and a North-South edge, to measured ECMP and automated validation. Return to the [series overview](telco-cloud.md).
