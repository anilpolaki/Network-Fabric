# Part 0 · Lab Setup & SR Linux Basics

**Level:** Beginner · **Lab:** [`labs/part-0-lab-setup`](https://github.com/anilpolaki/Network-Fabric/tree/main/labs/part-0-lab-setup) · [Open in Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1)

!!! abstract "What you will learn"
    - Three ways to run the series labs, including one that needs only a browser
    - How containerlab deploys, inspects and destroys a topology
    - The SR Linux CLI model: **running / candidate / state**, `info`, `show`, `diff` and `commit`
    - How every lab in this series is laid out, and how to jump to any part

---

## 1. Pick where to run the labs

The lab has 6 SR Linux routers, 6 Linux hosts and one FRR container. It needs about **8-10 GB of RAM** and 4 or more vCPUs.

=== "GitHub Codespaces (easiest)"

    Open the repository in a Codespace. Docker, containerlab, gnmic and all images are installed for you by `.devcontainer/setup.sh`.

    [Open in GitHub Codespaces](https://codespaces.new/anilpolaki/Network-Fabric?quickstart=1){ .md-button .md-button--primary }

    - Choose a **4-core / 16 GB** machine type or larger.
    - Personal GitHub accounts include a monthly free Codespaces quota. Check your usage in GitHub settings, and **stop the Codespace** when you're done.
    - The first start takes a few minutes while the images download.

=== "Linux VM or server"

    Any x86_64 Linux with Docker works: a local VM (UTM, VirtualBox, Multipass, OrbStack) or a cloud VM.

    ```bash
    curl -fsSL https://get.docker.com | sh
    bash -c "$(curl -sL https://get.containerlab.dev)"
    docker pull ghcr.io/nokia/srlinux:24.10.1
    sudo modprobe bonding vrf          # used by Parts 4 and 5
    git clone https://github.com/anilpolaki/Network-Fabric && cd Network-Fabric
    ```

=== "VS Code Dev Container"

    With Docker Desktop and the *Dev Containers* extension, use **Reopen in Container**. It uses the same `.devcontainer/` as Codespaces. On macOS this runs inside Docker Desktop's Linux VM. Check that your Docker setup can run the SR Linux image for your CPU architecture.

## 2. How the labs are organized

Every part has a **self-contained folder** that boots straight into the state where the previous part ended:

```text
labs/
├── part-3-irb/
│   ├── topology.clab.yml   # same 13-node topology in every part
│   ├── configs/            # startup config = Parts 1-2 already applied
│   ├── solution/           # what Part 3 adds (only the nodes it touches)
│   └── README.md
├── scripts/
│   ├── apply.sh            # push a folder of <node>.cfg files to the lab
│   ├── verify.py           # cumulative checks: --part N
│   ├── gnmi_validate.py    # Part 8: intent-based gNMI validation
│   ├── flows.sh, scapy_flows.py   # Part 7 traffic
└── _source/                # single source the part folders are generated from
```

Your workflow in every part:

```bash
cd labs/part-3-irb
sudo containerlab deploy -t topology.clab.yml    # start at the end of Part 2
# ... read the article, configure by hand ...
../scripts/apply.sh solution                     # or apply the answer
../scripts/verify.py --part 3                    # check your work
sudo containerlab destroy -t topology.clab.yml --cleanup
```

!!! note "One lab at a time"
    Every part uses the lab name `telco-cloud`, so node names such as `clab-telco-cloud-leaf1` are the same in all articles. Destroy one part's lab before deploying another.

## 3. Deploy the bare topology

```bash
cd labs/part-0-lab-setup
sudo containerlab deploy -t topology.clab.yml
```

The SR Linux nodes boot with **factory defaults**: no fabric configuration at all.

```bash
sudo containerlab inspect -t topology.clab.yml
```

```text
╭──────────────────────────────┬─────────────────────────────────────┬─────────┬────────────────╮
│             Name             │              Kind/Image             │  State  │ IPv4/6 Address │
├──────────────────────────────┼─────────────────────────────────────┼─────────┼────────────────┤
│ clab-telco-cloud-borderleaf1 │ nokia_srlinux                       │ running │ 172.30.30.x    │
│ clab-telco-cloud-client1     │ linux                               │ running │ 172.30.30.x    │
│ ...                          │                                     │         │                │
│ clab-telco-cloud-upf1        │ linux (quay.io/frrouting/frr:9.1.0) │ running │ 172.30.30.x    │
╰──────────────────────────────┴─────────────────────────────────────┴─────────┴────────────────╯
```

Get a picture of what you deployed:

```bash
sudo containerlab graph -t topology.clab.yml     # web view at http://localhost:50080
```

## 4. Getting into the nodes

```bash
ssh admin@clab-telco-cloud-leaf1                 # password: NokiaSrl1!
docker exec -it clab-telco-cloud-leaf1 sr_cli    # straight into the CLI
docker exec -it clab-telco-cloud-client1 bash    # a Linux host
docker exec -it clab-telco-cloud-upf1 vtysh      # the FRR "UPF"
```

## 5. SR Linux CLI in ten minutes

SR Linux is **model-driven**. Every command maps to a YANG path, and the same paths are used by gNMI in Part 8.

### Three datastores

| Mode | Prompt | What you see or do |
|---|---|---|
| **running** | `--{ running }--` | The active config. Read-only. |
| **candidate** | `--{ candidate shared default }--` | A scratch copy you edit, then `commit` |
| **state** | `--{ state }--` | Config **plus** operational state: counters, BGP sessions, routes |

```text
A:leaf1# info interface mgmt0                     # config (from running)
A:leaf1# info from state interface mgmt0 oper-state
A:leaf1# show interface brief                     # human-friendly summary
A:leaf1# show version
```

### Making a change

```text
A:leaf1# enter candidate
A:leaf1# set / interface system0 subinterface 0 ipv4 admin-state enable
A:leaf1# set / interface system0 subinterface 0 ipv4 address 10.0.0.11/32
A:leaf1# diff                                     # what will change?
A:leaf1# commit now                               # apply and leave candidate mode
```

Useful variations:

| Command | Use |
|---|---|
| `commit stay` | Commit but stay in candidate mode |
| `commit confirmed` | Auto-rollback in 10 min unless you `commit confirmed accept`. Use it whenever a change might cut off your own access. |
| `discard now` | Throw away uncommitted edits |
| `commit save` | Commit and save to the startup config |

### Finding your way

```text
A:leaf1# tree network-instance protocols bgp      # explore the schema
A:leaf1# set / network-instance default protocols bgp ?   # context help
A:leaf1# info flat network-instance default       # config as 'set' lines (the format of this series' .cfg files)
A:leaf1# info from state interface ethernet-1/{1,2} statistics out-octets   # ranges
A:leaf1# show network-instance * route-table ipv4-unicast summary           # wildcards
A:leaf1# info from state interface ethernet-1/1 oper-state | as json        # machine-readable
```

## 6. Capturing packets

Each containerlab node has its own network namespace, so you can capture on any port from the container host:

```bash
sudo ip netns exec clab-telco-cloud-leaf1 tcpdump -nni e1-1
```

Containerlab's [VS Code extension](https://containerlab.dev/manual/vsc-extension/) (pre-installed in the Codespace) can also start Wireshark captures from the topology view.

## 7. Try it

1. Configure `system0` with `10.0.0.11/32` on leaf1 by hand. Use `diff` before committing.
2. Run `info flat interface system0` and compare the result with `labs/part-1-underlay/solution/leaf1.cfg`.
3. Use `commit confirmed`, then let it roll back. Was the address removed?
4. Destroy the lab: `sudo containerlab destroy -t topology.clab.yml --cleanup`.

## Check yourself

- [ ] You can deploy, inspect and destroy a lab
- [ ] You know the difference between `info`, `info from state` and `show`
- [ ] You can make a change in candidate mode and see it with `diff` before you commit
- [ ] You know where each part's `solution/` folder is and what `apply.sh` and `verify.py` do

**Next:** [Part 1 · Telco Cloud Architecture & the IP Underlay →](part-1-underlay.md)
