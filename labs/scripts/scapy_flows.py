#!/usr/bin/env python3
"""Send UDP traffic as N distinct flows from a lab host (Part 7).

Vary the source port (same destination) or the destination address inside a
prefix, e.g. the UE pool behind upf1. Run it inside a host container:

  docker cp ../scripts/scapy_flows.py clab-telco-cloud-client1:/tmp/
  docker exec -it clab-telco-cloud-client1 sh -c \
    "apk add --no-cache py3-scapy >/dev/null && python3 /tmp/scapy_flows.py 10.10.10.2 --flows 64"

  # 256 flows towards different UE addresses (blackholed on upf1 after counting):
  python3 /tmp/scapy_flows.py 100.64.0.0/16 --flows 256 --vary dst
"""
import argparse
import ipaddress

from scapy.all import IP, UDP, Raw, send

ap = argparse.ArgumentParser()
ap.add_argument("dst", help="destination IP, or a prefix when --vary dst")
ap.add_argument("--flows", type=int, default=64)
ap.add_argument("--pkts", type=int, default=200, help="packets per flow")
ap.add_argument("--vary", choices=["sport", "dst"], default="sport")
ap.add_argument("--iface", default="eth1")
args = ap.parse_args()

if args.vary == "dst":
    hosts = ipaddress.ip_network(args.dst, strict=False).hosts()
    flows = [(str(next(hosts)), 10000) for _ in range(args.flows)]
else:
    flows = [(args.dst, 10000 + i) for i in range(args.flows)]

pkts = [IP(dst=d) / UDP(sport=sp, dport=5001) / Raw(b"x" * 1000)
        for d, sp in flows for _ in range(args.pkts)]
send(pkts, iface=args.iface, verbose=False)
print(f"sent {len(pkts)} packets in {len(flows)} flows (varying {args.vary})")
