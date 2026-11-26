# Publishing playbook

Working notes for releasing the Telco Cloud series. This file is not part of the site.

## Where to publish

| Role | Platform | Why |
|---|---|---|
| **Canonical home** | GitHub Pages (this repo, MkDocs) | You own it. Articles and labs are versioned together. Readers can open issues and PRs. Free. |
| **Distribution** | LinkedIn: an article or newsletter per part, plus a short post | Where telco and cloud network engineers already read. A newsletter notifies subscribers of each new part. |
| Optional syndication | Medium / Hashnode / dev.to | Extra reach. **Set the canonical URL** to the GitHub Pages article so search credits the original. |
| Labs | GitHub repo + Codespaces button | One click to a running lab, no install needed |

Recommended rhythm: **one part per 1-2 weeks**, published on the same weekday. Part 0 and Part 1 together as the launch.

## One-time setup

- [ ] `git add . && git commit` (the repo has no commits yet), then push `main`
- [ ] GitHub → Settings → Pages → Source: **GitHub Actions**. The `Publish site` workflow then deploys on every push to `main`.
- [ ] Check the site at https://anilpolaki.github.io/Network-Fabric/
- [ ] Open a Codespace from the README badge and confirm `.devcontainer/setup.sh` finishes. Note any kernel-module warnings: `bonding` for Part 4, `vrf` for Part 5.
- [ ] Decide how to handle unreleased parts. Either keep them out of `nav` in `mkdocs.yml` until release day, or mark them "coming soon" in the roadmap table.

## Per-part release checklist

**Validate the lab** (on a Linux host or a Codespace):

- [ ] `cd labs/part-N-* && sudo containerlab deploy -t topology.clab.yml` boots cleanly
- [ ] `../scripts/verify.py --part N-1` passes *before* the part's changes (proves the starting state)
- [ ] Walk the article by hand. Every command works and the outputs match in structure.
- [ ] `../scripts/apply.sh solution && ../scripts/verify.py --part N` passes
- [ ] Every "Break it" experiment behaves as described
- [ ] Replace representative CLI output in the article with **real output from your run** where it differs
- [ ] If you changed configs: edit `labs/_source/`, run `python3 labs/build.py`, commit both

**Publish:**

- [ ] Merge to `main`. CI runs `build.py --check` and `mkdocs build --strict`, then deploys.
- [ ] Tag the lab state: `git tag part-N && git push --tags` (readers can pin to it)
- [ ] LinkedIn article: problem statement, 2-3 key diagrams, key takeaways, then **link to the full article and lab**. Don't paste the whole lab.
- [ ] LinkedIn post: 3-5 lines, one diagram image, link
- [ ] Cross-post with the canonical URL (optional)
- [ ] Update the roadmap table to link the new part

## LinkedIn post template

```text
Telco Cloud Networking · Part N: <title>

<one-sentence problem a 5G Core / Telco Cloud engineer recognizes>

In this part:
• <concept 1>
• <concept 2>
• Hands-on lab: <milestone>, on Nokia SR Linux + containerlab

The lab runs in your browser (GitHub Codespaces) and boots straight into the end of Part N-1.

Article + lab: <link>
#TelcoCloud #EVPN #VXLAN #5GCore #DataCenter #containerlab #SRLinux
```

## Known items to validate on first real run

These SR Linux paths were written for 24.10 but haven't been run yet. Check them first:

- BGP multipath: `afi-safi ipv4-unicast multipath allow-multiple-as / maximum-paths`
- Route reflector: `group overlay route-reflector client / cluster-id`
- LAG: whether `lag member-speed` is required on the default platform type
- `apply.sh` piping into `sr_cli -ed --post "commit save"`
- Several `show` commands in the articles (`... bridge-table multicast-destinations`, ES detail)
- upf1: the FRR 9.1 container picking up the Linux VRF `oam` created after bgpd starts. If it doesn't, add `- /usr/lib/frr/frrinit.sh restart` as the last `exec` step.
- gnmic image tag `ghcr.io/openconfig/gnmic:0.38.2` in `gnmi_validate.py`
