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

> **Superseded in part, 2026-09-20.** Both machines are at UCSD now and Venus is
> on Wi-Fi, not `enp88s0`. The Venus table below, the `192.168.0.x` addresses and
> the netcheck are all house measurements. Read
> [Re-measured 2026-09-20, at UCSD](#re-measured-2026-09-20-at-ucsd--and-the-move-broke-something)
> for what is true in the room. The same convention as last time: the old numbers
> stay because other files were reasoned from them.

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

> **Wrong, and corrected 2026-09-20.** `tailscaled` *is* running on that machine.
> **Cloudflare WARP** was suppressing it — two full-tunnel WireGuard VPNs
> competing for system-wide capture on one host. The node comes up within a
> minute of an interactive logon and drops again. This paragraph's conclusion
> stood unchallenged for a month because "the daemon must be stopped" is the
> obvious reading of an offline node, and nobody looked on the machine itself.
> See [`machines.md`](machines.md).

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

## Re-measured 2026-09-20, at UCSD — and the move broke something

**Everything above was measured at the house.** Both machines are now in the
UCSD dorm, and the change that matters is not latency: **Venus is on Wi-Fi.**
`enp88s0` — "the route to everything" in the table above — has no cable and no
carrier. The dorm link is `wlp90s0` on `RESNET-PROTECTED`.

| | at the house (2026-09-14) | at UCSD (2026-09-20) |
|---|---|---|
| Venus's route to the internet | `enp88s0`, 1 GbE wired | **`wlp90s0`, Wi-Fi (`RESNET-PROTECTED`)** |
| Venus LAN address | `192.168.0.63/24` | **`100.112.71.94/18`** |
| gateway | `192.168.0.1` (ASUS) | `100.112.64.1` |
| public IP | `68.109.94.27` | **`128.54.176.213`** (UCSD) |
| nearest DERP | `lax`, 23 ms | `lax`, **33.7 ms** |
| IPv6 | yes | **no**, though the OS supports it |
| PortMapping | none offered | none offered |
| DNS search domains | — | `tail046a98.ts.net`, **`ucsd.edu`** |

The dorm provides Wi-Fi and Venus is using it, which answers item 13 of the
2026-09-17 architecture note: **no Ethernet wall jack is in use**, and no switch
needs buying on the strength of one.

### The Wi-Fi is slow to arrive, and that broke Caddy

This is the real finding, and it is a boot-order failure that only exists here:

```
10:21:13  boot
10:21:37  tailscaled starts; every bootstrap DERP is "network is unreachable"
10:21:38  wlp90s0 -> disconnected
10:23:09  wait-tailscale-ipv4 gives up after 90 s and releases Docker
10:23:11  dockerd starts the containers
10:25:02  NetworkManager finally activates 'RESNET-PROTECTED'   <-- 3m49s after boot
```

Venus has **no internet at all for nearly four minutes** after boot, because
associating with WPA2-Enterprise Wi-Fi is far slower than a wired link coming
up. `tailscale0` therefore had no IPv4 address inside the 90-second window that
`docker.service.d/10-wait-for-tailscale.conf` waits for.

The guard behaved exactly as designed — it warns and exits 0 rather than
blocking every unrelated container — and the symptom its own comment predicts
followed precisely:

```
$ docker inspect caddy --format '{{json .NetworkSettings}}'
{"SandboxID":"...","Ports":{},"Networks":{}}
```

Caddy was `Up` in `docker ps` with **no network attached at all**. The other
three containers in the stack were fine; Caddy is the only one that publishes a
port bound to a specific host address (`TS_BIND`), so it is the only one the
missing address could break. Consequences, all measured before the fix:

| | |
|---|---|
| `control.kaiwenlab.com` | connection refused — nothing listening on `:443` |
| every other `kaiwenlab.com` host on Venus | same |
| DNS inside the container | `127.0.0.53` — the host stub, which is nothing in an empty netns |
| ACME renewal | **failing**, every attempt: `lookup acme-v02.api.letsencrypt.org ... connection refused` |

The certificates had roughly 60 days left, so nothing had expired yet. Renewal
had simply stopped working, silently, and would have expired them in November.
**That is the part worth remembering**: the outage announces itself, but the
renewal failure would not have, until every site went untrusted at once.

`docker compose up -d --force-recreate caddy` fixed both at once — the container
came back on `172.18.0.5`, `:443` bound to the tailnet address, and container
DNS became `127.0.0.11`, Docker's embedded resolver. Verified afterwards:

| host | |
|---|---|
| `kaiwenlab.com` | 200 |
| `control.kaiwenlab.com` | 200 |
| `lab.kaiwenlab.com` | 200 |
| `music.kaiwenlab.com` | 302 (login) |
| `media.kaiwenlab.com` | 302 (login) |

**The fix is not durable.** It recurs on every reboot in this room, because
90 seconds is simply shorter than dorm Wi-Fi takes. Two changes would close it,
and both need root:

1. Raise the timeout `tailscale-online.service` passes to
   `wait-tailscale-ipv4` — 90 is a house number; 300 covers a four-minute
   association with room to spare.
2. **Raise `TimeoutStartSec` in the same unit, or step 1 does nothing.** It is
   120, and systemd kills a `Type=oneshot` service at that point no matter what
   argument the script was given — so a 300-second wait silently becomes a
   120-second one, which is still short of the 229 s this Wi-Fi actually took.
   Set it above the script's own timeout: 360 against 300.

   This is the kind of pair that has to be changed together and reads as two
   unrelated numbers. Raising one and not the other looks like a fix, passes
   inspection, and fails at the next boot for the original reason.
3. Add a guard that runs after `docker.service` and recreates Caddy when it
   lands with no network. The check is already written down in the drop-in's
   own comment, which is a sign it should be executed rather than described.

**Status 2026-09-29: all three are done.** 1 and 2 were already in place when
checked (`wait-tailscale-ipv4 300`, `TimeoutStartSec=360`). 3 is
`deploy/kai-container-recover.sh`, a user timer every two minutes: once
`tailscale0` has an address, any container that is up with no network is
recreated through its compose project, and any that failed to bind is started.
Install and the decision table are in `deploy/README.md`, *The
container-recovery guard*.

### The Wi-Fi loses its lease, and nothing asked for it back — fixed 2026-09-27

Three outages in one afternoon — 13:09, 16:02, 16:35 — each ended only when
someone ran `nmcli con up RESNET-PROTECTED` over the cable (the first after 23
minutes). Same sequence every time, from the NetworkManager and wpa_supplicant
journals:

1. Venus sits on the 5 GHz AP `24:d7:9c:1e:7b:4f` (5660 MHz, ~-61 dBm). The
   background scan (`bgscan simple:30:-65:300`) tries the **6 GHz** AP
   `e4:a4:1c:ef:41:38` (6215 MHz), where authentication fails at once.
2. It falls back to the 5 GHz AP. The first re-authentication often times out
   ("Authentication with 24:d7… timed out"); the second succeeds.
3. DHCPv4 restarts on the rejoin, fails ~15 s later — *"state changed no
   lease"* — and **is never tried again**.

Step 3 is the real fault. Router advertisements still gave the radio IPv6
addresses, and the connection had `ipv4.may-fail yes`, so to NetworkManager it
was a healthy IPv6 connection: device `connected`, no IPv4, no default route,
no tailnet. It will sit like that indefinitely. Every successful lease today
came from a *fresh* activation, never from the post-roam restart.

**Fixed in three layers, none needing root** (this user holds polkit
`network-control` and `settings.modify.system`):

| layer | change | why |
|---|---|---|
| trigger | `802-11-wireless.band a` | 5 GHz only. wpa_supplicant's `freq_list` now stops at 5825 MHz, so the doomed 6 GHz roams — present at the start of every outage — do not happen |
| cause | `ipv4.may-fail no` | a rejoin without IPv4 is a *failed* connection, which NetworkManager reactivates itself |
| backstop | `kai-wifi-watchdog` (user timer, `deploy/`) | no IPv4 default route on `wlp90s0` for two one-minute checks → `nmcli con up`. Leaves NetworkManager alone mid-activation; 5-minute cooldown |

Worst case is now ~2-3 minutes offline instead of "until a person notices".

The cost of `band a`: Venus cannot fall back to a 2.4 GHz-only AP. The dorm
has 5 GHz coverage, so that is a trade worth making; if Venus moves, check.
The pre-change settings are in `~/kai/netbackup/RESNET-PROTECTED-20260927.txt`
(secrets filtered out). To undo:

```bash
nmcli con modify RESNET-PROTECTED 802-11-wireless.band "" ipv4.may-fail yes
systemctl --user disable --now kai-wifi-watchdog.timer
```

### The tailnet address range overlaps UCSD's, and that is a live hazard

UCSD hands out `100.112.71.94/18` on the dorm Wi-Fi. That subnet is
`100.112.64.0/18`, and it sits **inside Tailscale's own CGNAT range**,
`100.64.0.0/10`.

Nothing is broken today. Every tailnet peer is outside `100.112.64.0/18`, and
Tailscale installs per-peer `/32` routes in table 52 rather than one `/10`, so
the specific routes win:

```
100.68.170.10    kaiwen-venus-series    <- outside the dorm subnet
100.114.70.81    desktop-i5bam9i        <- outside
100.83.252.30    iphone172              <- outside
```

But that is luck, not design. The day Tailscale assigns a node an address inside
`100.112.64.0/18`, that node becomes unreachable from Venus and the failure will
look like anything but an address collision. Worth knowing before it happens
rather than during.

### The direct link survived the move, and now carries everything

`kai-direct` is still there — a NetworkManager profile, so the reboot cost it
nothing, which is the whole reason it was made one:

| | |
|---|---|
| `enp89s0` | **2500 Mb/s, full duplex, carrier up** |
| Venus's address | `10.10.10.1/24`, `never-default` still honoured |
| `10.10.10.2` | **answers ARP** — `30:56:0f:42:3b:08`, re-learned after the entry was dropped |
| ICMP to `10.10.10.2` | 100% loss |
| TCP `10.10.10.2:11434` | unreachable |
| tailnet | `desktop-i5bam9i` offline, last seen ~45 min before this measurement |

**The ARP reply was the clue.** A host answers ARP only for an address it owns,
so `10.10.10.2` had been configured on the gaming PC — the half
[`machines.md`](machines.md) recorded as not done. What was missing was not the
address but the Windows firewall: the `10.10.10.0/24` link was an unidentified
network, so Windows classified it *Public* and dropped everything inbound,
ICMP included. Setting the profile to Private and re-scoping the Ollama rule to
`10.10.10.1` opened it.

That also settled one of the three hypotheses about Wake-on-LAN:
`30:56:0f:42:3b:08` is **the ethernet NIC**, not the Wi-Fi radio, because it is
answering on this cable. **The other two were settled the same evening by a
cold-boot test: turning Fast Startup off made Wake-on-LAN work** — full
shutdown, magic packet, ICMP reply in 40 s. What did *not* come back with it was
any TCP port, Ollama included; [`machines.md`](machines.md) has the measurement
and the likely cause (the link has no gateway, so Windows cannot identify it and
defaults it to the Public firewall profile).

#### Measured once the far end answered

| | |
|---|---|
| `ping 10.10.10.2` | **0.345 ms** avg, 0% loss over 5 |
| `GET /api/version` | `200 {"version":"0.34.2"}` in **1.09 ms** |
| registry probe | `gaming-pc` **online at 5.4 ms**; `local` 2.6 ms |
| `/status` | `nodes: 2, nodes_present: 2` |

**The GPU check was re-run, because Ollama had been upgraded.** `CLAUDE.md`
requires this after any upgrade on that machine: RDNA4 needs ROCm 7.x kernels
and a mismatch serves from the CPU with every health check green. 0.34.2 is
fine — `qwen3:14b` at `size_vram` 9.65 GB of `size` 9.65 GB, **100% GPU**, and
**56.5 tok/s**, slightly better than the 52.5 measured on 0.34.0.

So `KAI_NODES` and `KAI_VISION_BASE_URL` now both point at `10.10.10.2`.

#### Vision moved with it, and the 3080 never flinched

`qwen2.5vl:7b` on the satellite, asked to read a generated text card:

| | |
|---|---|
| returned | `VENUS 10.10.10.1` / `DIRECT LINK OK` — exact |
| cold | 23.2 s (model not resident) |
| warm | **1.47 s** |
| the 3080, throughout | **10571 MiB, unchanged** — `qwen3:14b` never evicted |

That last row is the entire argument for putting vision over there, and it is
now measured on the cable rather than through a relay.

#### But chat moved too, and that is a decision, not a measurement

This file used to say, in the section above: *"What has not happened is chat
moving."* That is no longer true. With the satellite probing at 4 ms instead of
28 ms through Los Angeles, the router now prefers it for ordinary conversation:

```
route: gaming-pc — "soonest node that can serve conversation;
                    gaming-pc is online at 4ms, already holding it"
```

The router is behaving correctly — it prefers the closest node that can do the
job, and the job is now genuinely close. **Kai does not depend on the
satellite**: earlier the same day, with that machine off, chat answered locally
in 0.58 s and `/status` reported `nodes_present: 1` with nothing failing. The
fallback is measured, not assumed.

What is worth deciding deliberately is whether the *everyday* path should run
through a machine that sleeps. Two facts bear on it:

- **The satellite is now the tighter card.** It holds `qwen3:14b` *and*
  `qwen2.5vl:7b` — 15.13 GB of ~16 GB, leaving **0.87 GB**. The 3080 has more
  headroom than the 9070 XT does.
- **It still will not wake on demand**, so "asleep" means a fallback to local
  rather than a wake-and-serve.

`docs/router.md` records the rule; this is the first time the rule has actually
moved conversation off the local GPU.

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
