#!/usr/bin/env python3
"""Part 8 - validate live fabric state over gNMI against declared intent.

Intent lives in expectations.json (per node: BGP sessions per network-instance,
interfaces that must be up, Ethernet Segments, routes per VRF).

Uses the gnmic CLI. If gnmic is not installed locally it runs the gnmic
container on the lab's management network, so the only requirement is Docker.

    ./gnmi_validate.py                      # all nodes
    ./gnmi_validate.py --node leaf1 -v      # one node, print every check
    ./gnmi_validate.py --intent my.json     # your own intent file
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

LAB = "telco-cloud"
MGMT_NET = "telco-cloud-mgmt"
GNMIC_IMAGE = "ghcr.io/openconfig/gnmic:0.38.2"
USER, PASSWORD = "admin", "NokiaSrl1!"


def gnmic_get(node, path):
    """Return a list of (path, value) pairs for a gNMI Get, [] on error."""
    target = f"clab-{LAB}-{node}:57400"
    args = ["-a", target, "-u", USER, "-p", PASSWORD, "--skip-verify",
            "-e", "json_ietf", "--format", "flat", "get", "--path", path]
    if shutil.which("gnmic"):
        cmd = ["gnmic", *args]
    else:
        cmd = ["docker", "run", "--rm", "--network", MGMT_NET, GNMIC_IMAGE, *args]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        return []
    pairs = []
    for line in p.stdout.splitlines():
        if ": " in line:
            k, v = line.rsplit(": ", 1)
            pairs.append((k.strip(), v.strip().strip('"')))
    return pairs


def key(path, name):
    m = re.search(rf"{re.escape(name)}=([^\]]+)\]", path)
    return m.group(1) if m else None


class Report:
    def __init__(self, verbose):
        self.verbose, self.failed, self.total = verbose, [], 0

    def check(self, node, what, ok, detail=""):
        self.total += 1
        if not ok:
            self.failed.append(f"{node}: {what} {detail}".rstrip())
        if self.verbose or not ok:
            print(f"  [{'PASS' if ok else 'FAIL'}] {node}: {what} {'' if ok else detail}".rstrip())


def validate(node, intent, r):
    if "bgp_established" in intent:
        pairs = gnmic_get(node, "/network-instance[name=*]/protocols/bgp/neighbor[peer-address=*]/session-state")
        up = Counter(key(p, "name") for p, v in pairs if v.lower() == "established")
        for ni, want in intent["bgp_established"].items():
            r.check(node, f"{want} BGP sessions established in {ni}", up[ni] >= want, f"(got {up[ni]})")

    if "interfaces_up" in intent:
        pairs = gnmic_get(node, "/interface[name=*]/oper-state")
        state = {key(p, "name"): v.lower() for p, v in pairs}
        for ifname in intent["interfaces_up"]:
            r.check(node, f"interface {ifname} oper-state up", state.get(ifname) == "up",
                    f"(got {state.get(ifname, 'missing')})")

    if "ethernet_segments_up" in intent:
        pairs = gnmic_get(node, "/system/network-instance/protocols/evpn/ethernet-segments"
                                "/bgp-instance[id=1]/ethernet-segment[name=*]/oper-state")
        state = {key(p, "name"): v.lower() for p, v in pairs}
        for es in intent["ethernet_segments_up"]:
            r.check(node, f"ethernet-segment {es} up", state.get(es) == "up", f"(got {state.get(es, 'missing')})")

    for ni, prefixes in intent.get("routes", {}).items():
        pairs = gnmic_get(node, f"/network-instance[name={ni}]/route-table/ipv4-unicast/route/active")
        active = {key(p, "ipv4-prefix") for p, v in pairs if v.lower() == "true"}
        for pfx in prefixes:
            r.check(node, f"active route {pfx} in {ni}", pfx in active)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intent", default=str(Path(__file__).with_name("expectations.json")))
    ap.add_argument("--node", action="append", help="limit to node(s)")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="only print the summary line")
    args = ap.parse_args()

    intent = {k: v for k, v in json.loads(Path(args.intent).read_text()).items() if not k.startswith("_")}
    r = Report(args.verbose and not args.quiet)
    for node, node_intent in intent.items():
        if args.node and node not in args.node:
            continue
        if not args.quiet:
            print(f"{node}")
        validate(node, node_intent, r)

    print(f"{r.total - len(r.failed)}/{r.total} checks passed")
    sys.exit(1 if r.failed else 0)


if __name__ == "__main__":
    main()
