# Network Fabric

Hands-on notes and **containerlab** labs on data center fabrics for **Telco Cloud**. The focus is the network that carries 5G Core, IMS and RAN workloads: IP underlays, EVPN-VXLAN overlays, multihoming and the North-South edge.

Every lab runs on **Nokia SR Linux** and lightweight Linux containers, on a laptop or a small Linux VM.

<div class="grid cards" markdown>

- **[Telco Cloud Series](series/telco-cloud.md)**

    Nine parts, from lab setup and a Leaf-Spine underlay to CNF peering, the North-South edge and automated validation. Every part has its own ready-to-run lab.

- **[Containerlabs](labs.md)**

    Prerequisites, how to deploy the lab, the addressing plan, and how to jump to any part.

- **[Articles](blog/index.md)**

    Shorter deep dives and field notes.

</div>

## Repository layout

```text
Network-Fabric/
├── docs/                      # This site (MkDocs Material)
│   ├── series/                # Telco Cloud series, Parts 1-6
│   ├── blog/                  # Articles
│   └── labs.md
├── labs/
│   ├── part-0-lab-setup/ … part-8-automation/   # one self-contained lab per part (generated)
│   ├── scripts/           # apply.sh, verify.py, gnmi_validate.py, traffic generators
│   ├── _source/           # single source the part folders are generated from
│   └── build.py
└── .devcontainer/         # GitHub Codespaces setup
```

## Build the site locally

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
mkdocs serve      # http://127.0.0.1:8000
```
