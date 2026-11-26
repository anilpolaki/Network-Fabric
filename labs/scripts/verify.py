#!/usr/bin/env python3
"""Control-plane and data-plane checks for the Telco Cloud lab.

Each check is cumulative: --part 4 runs the checks for Parts 1-4.
Uses only "docker exec", so it needs no extra Python packages.

    ./scripts/verify.py --part 3
"""
import argparse
import subprocess
import sys
from pathlib import Path

LAB = "telco-cloud"
GREEN, RED, RESET = "\033[32m", "\033[31m", "\033[0m"
failures = 0


def sh(node, cmd):
    """Run a command in a lab container; return (rc, stdout)."""
    p = subprocess.run(["docker", "exec", f"clab-{LAB}-{node}", *cmd],
                       capture_output=True, text=True)
    return p.returncode, p.stdout


def srl(node, cli):
    return sh(node, ["sr_cli", cli])[1]


def check(name, ok, detail=""):
    global failures
    mark = f"{GREEN}PASS{RESET}" if ok else f"{RED}FAIL{RESET}"
    print(f"  [{mark}] {name}" + (f"  ({detail})" if detail and not ok else ""))
    failures += 0 if ok else 1


def bgp_established(node, netinst="default"):
    out = srl(node, f"show network-instance {netinst} protocols bgp neighbor")
    return out.lower().count("established")


def ping(src, dst, count=3):
    rc, _ = sh(src, ["ping", "-c", str(count), "-W", "1", dst])
    return rc == 0


def part1():
    print("Part 1 - IP underlay")
    expected = {"spine1": 3, "spine2": 3, "leaf1": 2, "leaf2": 2,
                "borderleaf1": 4, "dcgw1": 2}
    for node, n in expected.items():
        got = bgp_established(node)
        check(f"{node}: >= {n} underlay BGP sessions established", got >= n, f"got {got}")
    out = srl("leaf1", "show network-instance default route-table ipv4-unicast summary")
    for lo in ["10.0.0.1/32", "10.0.0.2/32", "10.0.0.12/32", "10.0.0.13/32", "10.0.0.21/32"]:
        check(f"leaf1 has route to loopback {lo}", lo in out)
    rc, _ = sh("leaf1", ["sr_cli", "ping network-instance default 10.0.0.21 -c 2 -I 10.0.0.11"])
    check("leaf1 system0 -> dcgw1 system0 ping", rc == 0)


def part2():
    print("Part 2 - EVPN overlay / L2")
    for node, n in {"spine1": 6, "leaf1": 4, "leaf2": 4, "borderleaf1": 4}.items():
        got = bgp_established(node)
        check(f"{node}: >= {n} total BGP sessions (underlay+overlay)", got >= n, f"got {got}")
    check("client1 -> client2 (same subnet, L2 over VXLAN)", ping("client1", "10.10.10.2"))
    out = srl("leaf1", "show network-instance mac-vrf-10 bridge-table mac-table all")
    check("leaf1 mac-vrf-10 has EVPN-learned MACs", "evpn" in out.lower())


def part3():
    print("Part 3 - Anycast gateway / symmetric IRB")
    check("client1 -> anycast GW 10.10.10.254", ping("client1", "10.10.10.254"))
    check("client3 -> anycast GW 10.20.20.254", ping("client3", "10.20.20.254"))
    check("client1 (leaf1) -> client3 (leaf2) inter-subnet", ping("client1", "10.20.20.3"))
    out = srl("leaf1", "show network-instance tenant-a route-table ipv4-unicast summary")
    check("leaf1 tenant-a has 10.20.20.0/24 from EVPN", "10.20.20.0/24" in out)


def part4():
    print("Part 4 - EVPN multihoming")
    for leaf in ("leaf1", "leaf2"):
        out = srl(leaf, "show interface lag1")
        check(f"{leaf}: lag1 is up", "oper-state up" in out.lower() or " up " in out.lower())
    out = srl("leaf1", "show system network-instance ethernet-segments")
    check("ES-client4 present on leaf1", "ES-client4" in out)
    check("client4 (dual-homed) -> client2", ping("client4", "10.10.10.2"))
    check("client4 (dual-homed) -> client3", ping("client4", "10.20.20.3"))


def part5():
    print("Part 5 - Multi-VRF compute & CNF BGP peering (upf1)")
    for leaf in ("leaf1", "leaf2"):
        check(f"{leaf}: tenant-a eBGP to upf1 established", bgp_established(leaf, "tenant-a") >= 1)
        check(f"{leaf}: oam eBGP to upf1 established", bgp_established(leaf, "oam") >= 1)
    out = srl("leaf1", "show network-instance tenant-a route-table ipv4-unicast summary")
    check("leaf1 tenant-a has UE pool 100.64.0.0/16", "100.64.0.0/16" in out)
    out = srl("leaf1", "show network-instance oam route-table ipv4-unicast summary")
    check("leaf1 oam has upf1 OAM address 10.200.255.1/32", "10.200.255.1/32" in out)
    check("client3 -> upf1 user-plane address 10.30.30.1", ping("client3", "10.30.30.1"))
    check("VRF isolation: client1 cannot reach upf1 OAM 10.200.255.1",
          not ping("client1", "10.200.255.1", count=2))


def part6():
    print("Part 6 - North-South via Border Leaf / DCGW")
    check("borderleaf1 tenant-a eBGP to dcgw1 established", bgp_established("borderleaf1", "tenant-a") >= 1)
    out = srl("dcgw1", "show network-instance internet route-table ipv4-unicast summary")
    check("dcgw1 learned 10.10.10.0/24 from fabric", "10.10.10.0/24" in out)
    check("dcgw1 learned UE pool 100.64.0.0/16", "100.64.0.0/16" in out)
    check("client1 -> ext1 (192.0.2.10)", ping("client1", "192.0.2.10"))
    check("ext1 -> client3 (10.20.20.3)", ping("ext1", "10.20.20.3"))
    check("ext1 -> UE pool address 100.64.0.1 on upf1", ping("ext1", "100.64.0.1"))


def part7():
    print("Part 7 - ECMP")
    out = srl("leaf1", "show network-instance default route-table ipv4-unicast prefix 10.0.0.12/32")
    check("leaf1 -> leaf2 loopback has 2 next-hops (both spines)", out.count("ethernet-1/") >= 2, "see output manually")
    out = srl("borderleaf1", "show network-instance tenant-a route-table ipv4-unicast prefix 100.64.0.0/16")
    check("borderleaf1 UE pool ECMP to leaf1 + leaf2", "10.0.0.11" in out and "10.0.0.12" in out)
    check("iperf3 present on client hosts", sh("client1", ["which", "iperf3"])[0] == 0)


def part8():
    print("Part 8 - gNMI reachability")
    p = subprocess.run(["python3", str(Path(__file__).with_name("gnmi_validate.py")), "--quiet"],
                       capture_output=True, text=True)
    check("gnmi_validate.py passes", p.returncode == 0, p.stdout.strip().splitlines()[-1] if p.stdout else p.stderr[-200:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", type=int, default=1, choices=range(1, 9))
    args = ap.parse_args()
    for fn in [part1, part2, part3, part4, part5, part6, part7, part8][: args.part]:
        fn()
    print(f"\n{'All checks passed' if not failures else f'{failures} check(s) failed'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
