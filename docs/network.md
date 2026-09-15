# The network between the machines

`CLAUDE.md` has said since the beginning: *do not implement remote model
execution until the real network/API architecture between these machines has
been inspected and written down.* This is that inspection.

**Re-measured 2026-09-14, and the answer changed.** The mini PC has been moved
to the house, and the two machines are now on the same LAN behind an ASUS router
in AP mode. The previous version of this file said they were at different
premises, 86–95 ms apart through a Tailscale relay in Los Angeles. That was true
when it was measured on 2026-08-25 and it is not true now. The old measurement
is kept at the bottom rather than deleted: conclusions elsewhere in this
repository were drawn from it, and knowing what they were drawn from is how they
get revisited.

The short version now: **the two machines are on the same wire, 0.35 ms apart,
and nothing is listening on either of them.** The distance argument is gone.
What was blocked on physics is now blocked on configuration.

## Venus — the runtime, and the machine this was measured from

| | |
|---|---|
| link | `enp88s0`, **1000 Mb/s full duplex**, link detected |
| LAN address | `192.168.0.63/24` (DHCP) |
| gateway | `192.168.0.1`, MAC `40:75:c3:42:36:e7` — an ASUSTek device |
| **public IP** | **`68.109.94.27`** |
| tailnet | `100.68.170.10` |

**The host is on ethernet.** `wlp90s0` is `DOWN`/`NO-CARRIER`, and `CLAUDE.md`'s
standing complaint that an always-on runtime was serving models over Wi-Fi is
answered by the move rather than by a decision. Two SFP+ ports
(`enp3s0f0np0`, `enp3s0f1np1`) are also down and unused — the box has faster
ports than the one it is using, and nothing at the other end of them yet.

## The gaming PC — on the same LAN, and identified

| | |
|---|---|
| LAN address | `192.168.0.136` |
| name | `DESKTOP-I5BAM9I`, workgroup `WORKGROUP` (NetBIOS node status query) |
| OS | Windows — `SSH-2.0-OpenSSH_for_Windows_9.5` |
| open | 22 (OpenSSH), 445 (SMB) |
| tailnet | `100.114.70.81` — **offline**, last seen about three hours before this measurement |

How we know it is the same premises and not a coincidence of subnets: Venus's
public address is now `68.109.94.27`, which is the address the *gaming PC*
answered from on 2026-08-25, when Venus answered from `76.170.7.174`. The two
machines now share a WAN address. That is the measurement; "they are in the same
room" is the thing it is evidence for.

## Latency, measured

| path | RTT |
|---|---|
| Venus → itself | 0.15 ms |
| Venus → gaming PC (**LAN**) | **0.35 ms** |
| Venus → gateway | 1.4 ms |
| Venus → nearest DERP (`lax`) | 23 ms |
| Venus → gaming PC *before the move* (DERP relay) | 86–95 ms |

Roughly 250× closer than it was. Note that the gateway answers *slower* than the
gaming PC does — that is a router being busy, not a route being long, and it is
worth knowing only because it means the ASUS is not on the path between the two
machines in any way that costs anything.

## The tailnet path is dead, and that is now the awkward part

```
$ tailscale ping -c 2 100.114.70.81          # from Venus
ping "100.114.70.81" timed out
ping "100.114.70.81" timed out
no reply
```

`tailscale status` reports `DESKTOP-I5BAM9I` offline. The machine itself is
plainly up: it answers SSH and SMB on the LAN, half a millisecond away. So
`tailscaled` is not running on it, and **every address this repository has ever
recorded for that machine is a tailnet address** — which is to say, Kai knows it
by the one name that currently does not resolve to anything.

Whatever Kai is eventually told about this machine should be told in LAN terms.
One caveat before that happens: `192.168.0.136` is a DHCP lease and can move. A
reservation on the ASUS, or a static lease, is the fix, and it has not been done.

## Something is listening, as of 18:44 the same day

Both rows below were closed when this file was rewritten at 17:07. Ollama was
installed on the gaming PC that evening, and the local container was brought
back when its eGPU was reconnected.

| host | port | service | state |
|---|---|---|---|
| gaming PC | 11434 | Ollama 0.34.0 | **open**, bound `0.0.0.0`, firewalled to `192.168.0.63` only |
| gaming PC | 1234 | LM Studio | closed — not installed, deliberately |
| Venus | 11434 | Ollama | open (localhost only, containerised) |

**Ollama rather than LM Studio**, because `brain.adapters.PROVIDERS` is
`("ollama", "echo")`: an LM Studio node can be probed and never called, and
`tests/test_router.py` pins that gap on purpose. Installing the thing the old
version of this document assumed would have produced a node that looked healthy
and served nothing.

Measured from Venus, through the firewall rule — which is the only test that
proves the rule as well as the server:

| | |
|---|---|
| `GET /api/version` | `200 {"version":"0.34.0"}` |
| probe latency | 1.9 ms steady state; **645 ms** on the first request after idle |
| `qwen3:14b` | 9.65 GB resident, `size_vram` 9.65 GB — **100% GPU** |
| throughput | 128 tokens in 2.44 s = **52.5 tok/s**, after a 7.7 s load |

That 100% matters more than the speed. RDNA4 (`gfx1201`) only has kernels in
ROCm 7.x, and the Ollama Windows installer shipped ROCm 6.4.2 libraries for much
of 2026 — a mismatch that does not fail, it serves from the CPU while every
health check stays green. 0.34.0 evidently bundles ROCm 7; 52 tok/s is the
published figure for this card with native support, and a CPU fallback would be
roughly fortyfold slower. Anyone upgrading Ollama on that machine should re-run
this check rather than assume it stays true.

The 645 ms cold figure is worth remembering too: `DEGRADED_ABOVE_MS` is 750 ms,
so a first probe after a long idle lands near the line. A node marked `degraded`
on the first refresh of the day and `online` thereafter is this, not a fault.

## Netcheck, before and after

| | 2026-08-25 (old site) | 2026-09-14 (here) |
|---|---|---|
| UDP | true | true |
| IPv4 | `76.170.7.174` | `68.109.94.27` |
| IPv6 | not recorded | yes, `2600:8802:190d:ee00::/64` |
| MappingVariesByDestIP | false | false |
| PortMapping | UPnP, NAT-PMP, PCP | **none offered** |
| Nearest DERP | `lax`, 25 ms | `lax`, 23 ms |

Losing all three port-mapping protocols is the one regression, and it costs
nothing today: NAT traversal matters for reaching this machine from outside the
house, which is now not where the other machine is. It would matter again the
day a phone or an off-site host needs a direct path in.

## What this means for Modules 11, 12 and 29

Half the reasoning those modules were built on has expired, and it is worth
being precise about which half.

**Still true.** Nodes are configured, never discovered. Capabilities come back
from the node rather than from a belief about it. A registered node that is
offline is a useful thing for Kai to know — and the gaming PC has been exactly
that for a month, which is the case Module 11 exists for.

**No longer true.** *"The second machine is 90 ms away, so interactive work must
never go there."* On this LAN it is 0.35 ms — nearer than the DERP relay by two
orders of magnitude, and near enough that distance alone no longer settles the
question the way `docs/router.md` says it does. The router's rule (prefer the
closest node that can do the job) is unchanged and still right; what has changed
is that the second machine is no longer obviously far.

**Newly true.** There is a second GPU, and Kai is configured to see it:

```
KAI_NODES=gaming-pc=ollama@http://192.168.0.136:11434
```

`GET /nodes` reports two online nodes for the first time — `local` at 3 ms and
`gaming-pc` at 4 ms, both serving `qwen3:14b`. `/status` says
`nodes: 2, nodes_present: 2`.

**And it started earning its place the same evening.** `qwen2.5vl:7b` was
pulled onto it and `KAI_VISION_BASE_URL` pointed at it, so Kai can now describe
an image — 0.51 s on a repeat call — while the 3080 holds `qwen3:14b`
throughout. Doing that locally used to evict the chat model and charge 9.1 s to
load it back, which is why vision shipped switched off.

What has *not* happened is chat moving. Ordinary conversation still lands
locally — because `/chat` calls the configured brain directly, *not* because the
registry prefers it: both machines serve `qwen3:14b` and now probe within noise
of each other, with the remote one winning most refreshes
([`router.md`](router.md) records eight of them and why it matters).

The lesson is narrower than "two nodes are better than one" — the second machine
is worth what it can do that the first cannot.

## To make the link good

1. ~~**Turn on LM Studio's network server.**~~ **Overtaken 2026-09-14** — Ollama
   was installed instead, for the adapter reason above, and answers on 11434.
2. **Decide which address Kai uses for that machine, and pin it.** Still open,
   and now the weakest part of the setup: `192.168.0.136` is a DHCP lease, and
   the day it moves the node goes offline with a correct and thoroughly
   confusing explanation. A reservation on the ASUS is the fix. `tailscaled` is
   still stopped on that machine, so the tailnet address remains no help.
3. ~~**Move the runtime off Wi-Fi.**~~ **Done**, by the move rather than by
   anyone deciding: 1 GbE, with two unused SFP+ ports if it ever matters.

---

## Provenance: the measurement of 2026-08-25

Kept because the conclusions in `specs/11-nodes.md`, `specs/12-router.md`,
`specs/29-multi-device.md` and `specs/31-release.md` were reasoned from it. It
described the world before the mini PC moved.

**What it found.** The gaming PC was not on the same network as the runtime, and
the runtime could not reach it directly:

| Tailnet IP | Name | OS | Role |
|---|---|---|---|
| `100.68.170.10` | `kaiwen-venus-series` | Linux | the runtime. Owns the RTX 3080 |
| `100.114.70.81` | `desktop-i5bam9i` | Windows | the gaming PC. RX 9070 XT, LM Studio |
| `100.100.43.67` | `kaiwen-work-…-q35-…` | Linux | ~~the development VM~~ — retired 2026-09-05; still on the tailnet, still should be removed |
| `100.126.100.108` | `zhaos-macbook-air` | macOS | not part of Kai |

The two were at different premises — public addresses `76.170.7.174` and
`68.109.94.27` — and Venus reached the gaming PC only through Tailscale's Los
Angeles relay:

```
$ tailscale ping 100.114.70.81            # from Venus, 2026-08-25
pong from desktop-i5bam9i via DERP(lax) in 90ms
direct connection not established
```

Venus was not the reason: its NAT was easy, UDP worked, and UPnP, NAT-PMP and
PCP were all available. The development VM *did* get a direct path to the gaming
PC (43 ms), so a direct path was possible in principle and was failing between
that specific pair.

Venus was on Wi-Fi at `10.168.168.239/24` behind an OpenWrt gateway. Ports 1234
and 11434 were closed on the gaming PC then too.

**The conclusion drawn at the time**, and the one that has now expired: 90 ms was
the floor before a single token, which is fine for a nightly batch and wrong for
a person mid-sentence — so Module 12 must not treat the gaming PC as a peer of
the local GPU, and Module 11's interesting path was the unhappy one.
