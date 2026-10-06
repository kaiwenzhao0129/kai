# The machines, and what each one is for

Decided 2026-09-17: **two computers, not three.** The planned third machine — a
dedicated always-on box carrying the camera, microphone, touch display and the
companion — is cancelled. Venus takes that role as well.

    VENUS       Kai's always-on home: brain, senses, face, services
    GAMING PC   an optional compute satellite

Every number below was measured on Venus rather than assumed, because this
file's whole purpose is to stop the next decision being made against a
remembered machine.

## Venus, measured 2026-09-17

| | |
|---|---|
| CPU | i5-12600H, 16 threads |
| RAM | **30 GB** (7 used, 22 available) — the plan said 26 |
| discrete GPU | RTX 3080 12 GB in an ADTLINK UT3G USB4 enclosure — `card1`, `nvidia` |
| **integrated GPU** | **Intel Alder Lake-P, `00:02.0` — `card0`, `i915`, render node present** |
| ethernet 1 | `enp88s0`, 1000 Mb/s, `192.168.0.63`, the route to everything |
| ethernet 2 | `enp89s0`, **2500 Mb/s, carrier up, no address** — see below |
| SFP+ | two ports, no carrier, unused |
| camera | Microdia USB camera (`0c45:6360`), `/dev/video0`; on-demand V4L2 capture tested 2026-10-05 |
| audio | 9 playback devices, 1 capture device |
| VRAM in use | 10.48 of 12 GB with the chat model and the embedder resident |

**The iGPU is real and usable.** That matters because the whole rendering plan
rests on it: `card0` is driven by `i915` and has its own render node, so a
companion can be drawn without touching the 3080. This was checked rather than
hoped for — an eGPU machine can perfectly well have its integrated graphics
disabled in firmware, and this one does not.

## The division of labour

The 3080 is a scarce resource, not the default answer:

| | runs |
|---|---|
| Venus CPU | orchestration, web services, capture, preprocessing, the companion application |
| Venus iGPU | display, touch, 2D and light 3D companion, animation, UI |
| Venus RTX 3080 | the LLM and anything that needs CUDA. **10.48 of 12 GB is already spoken for** |
| Gaming PC RX 9070 XT | heavy vision, larger models, experiments — when it is on |

**The companion does not get the 3080 because the 3080 exists.** With 1.5 GB
free, a renderer that took VRAM would evict the chat model, and
[`vision.md`](vision.md) measures what that costs: 9.1 s for the next typed
question. Reassess only if the companion becomes a genuinely heavy 3D scene.

## Kai must not depend on the satellite

The requirement is that Venus alone is a complete Kai, and on 2026-09-17 that
stopped being theoretical: the gaming PC became unreachable (below) and

```
brain   qwen3:14b available
checks  0 failing
nodes   1 / 2
chat    answered in 0.21 s, and recalled the UCSD move from memory
```

The registry reported the satellite `offline` and nothing else changed, which is
what Module 11 was built for.

## The direct link is plugged in and carries nothing

A 2.5 GbE cable now runs between the two machines. Measured:

- `enp89s0` has **carrier at 2500 Mb/s**, so the far end's NIC is powered.
- Something answers ICMPv6 on it in **0.057 ms** — six times faster than the
  0.35 ms through the router.
- **Venus has no address on it**, v4 or v6. NetworkManager has no profile for
  the interface; only `enp88s0` is activated.
- TCP therefore fails with *network is unreachable*: a ping needs no source
  address and a connection does.
- The gaming PC's MAC is no longer anywhere on the LAN and `192.168.0.136` does
  not answer, so its single ethernet port is now on this cable and it has no
  other wired path.

### The cable itself is excellent

Measured while the peer was still answering:

| | |
|---|---|
| negotiated | 2500 Mb/s, full duplex, auto-negotiated, `igc`, MTU 1500 |
| 100 × 64-byte | 0% loss, **0.030 ms** average, 0.009 ms jitter |
| 30 × 1400-byte | 0% loss, 0.046 ms — full-size frames pass clean |
| NIC errors | 0 errors, 0 drops, 0 collisions, throughout |
| the router path, for comparison | **0.975 ms** |

Thirty microseconds against a millisecond: about **32× faster than going through
the router**, which is the entire reason the cable exists.

### Venus's half is configured

Done 2026-09-17, as a NetworkManager profile so it survives a reboot:

```bash
nmcli con add type ethernet ifname enp89s0 con-name kai-direct \
  ipv4.method manual ipv4.addresses 10.10.10.1/24 \
  ipv4.never-default yes ipv6.method link-local
```

`never-default` matters: this link reaches one machine and no internet, and a
default route down it would black-hole everything. Verified afterwards — the
default route still goes via `enp88s0`, and `10.10.10.0/24` is link-scoped.

### The satellite's half is done, and the link now carries the work

**Done 2026-09-20, at UCSD.** The address was already configured; what blocked
it was the Windows firewall treating the `10.10.10.0/24` link as a *Public*
network and dropping everything inbound, ICMP included. With the profile set to
Private and the Ollama rule re-scoped to `10.10.10.1`, the link carries traffic:
**ping 0.345 ms, `GET /api/version` 200 in 1.09 ms**, and the node probes online
at 5.4 ms. `KAI_NODES` and `KAI_VISION_BASE_URL` both point at it now.

So the commands below are no longer a to-do list — they are the record of what
was run.

Two PowerShell commands on the gaming PC, as administrator. **No gateway** — the
same reason as above:

```powershell
New-NetIPAddress -InterfaceAlias "Ethernet" -IPAddress 10.10.10.2 -PrefixLength 24
Set-NetFirewallRule -Name "Ollama-from-Venus" -RemoteAddress 10.10.10.1
```

That machine also needs **Wi-Fi for internet**, because its only ethernet port is
now on this cable.

#### The satellite now serves before anyone logs in

Configured on the gaming PC 2026-09-20, and it changes what "optional compute
satellite" can mean.

Ollama used to start from the Startup folder, which means *at logon*. That is
fine for a machine someone sits at and useless for one Venus wakes: after a cold
boot nobody is logged in, so Venus would wake the box to a machine with no
Ollama on it. It now runs from a scheduled task instead:

| | |
|---|---|
| task | `Ollama Server` |
| trigger | `MSFT_TaskBootTrigger` — **at boot, no login required** |
| identity | `NT AUTHORITY\SYSTEM`, RunLevel Highest |
| runs | `C:\ProgramData\Ollama\start-ollama-server.cmd` |
| on failure | restarts 3x at 1-minute intervals, no time limit |

The wrapper script exists because a scheduled task cannot carry environment
variables, and **`OLLAMA_MODELS` is load-bearing**: `OLLAMA_HOST` had been set at
*User* scope, which a SYSTEM task never sees, and without an explicit models
path SYSTEM looks in `systemprofile` and reports zero models while 14.2 GB sit
untouched in the user profile. Pinned explicitly, `/api/tags` returns both
models.

**The GPU concern did not materialise, and it was tested rather than assumed.**
Session-0 SYSTEM services can lose GPU access; here `qwen3:14b` loaded through
the SYSTEM-run server reports fully resident in VRAM on the RX 9070 XT.

Two things to hold onto:

- **Ollama now runs as SYSTEM and listens on `0.0.0.0:11434`.** That is a
  privilege increase on a listening service, and the Windows firewall rule
  scoped to `10.10.10.1` is now the *only* thing limiting who reaches it. The
  rule is load-bearing in a way it was not before.
- **The tray app still autostarts from the Startup folder.** Harmless — the
  SYSTEM server claims the port at boot, long before logon, so the tray app
  attaches rather than fights — but two things managing one server is one more
  than needed.

Undo is `Unregister-ScheduledTask -TaskName 'Ollama Server'`.

**Fast Startup is off** — `HiberbootEnabled = 0`, confirmed independently by
`powercfg /a` reporting *"Fast Startup: This action is disabled in the current
system policy"*. That was one of the two remaining Wake-on-LAN suspects.

#### Cold-boot tested the same evening: half of it works

The test was run — full shutdown, magic packet from Venus, then poll. It split
cleanly, and the half that failed is not the half anyone expected.

**Wake-on-LAN works.** This is the first time, after two previous attempts
failed:

```
shutdown            link drops 2500 -> 10 Mb/s, carrier still up, ARP FAILED
magic packet        4 targets x3: 10.10.10.255 and 255.255.255.255, ports 9 and 7
t+15s               link back to 2500 Mb/s
t+40s               ICMP reply
```

**The 10 Mb/s is the tell.** A NIC holding carrier at the lowest negotiated
speed with the host powered off is a NIC on standby power with the magic-packet
filter armed. Watch for that number on any future WoL question: 10 Mb/s means
armed, no carrier means not.

Turning Fast Startup off is what changed, so that was the cause all along — not
the adapter property, and certainly not the MAC belonging to the Wi-Fi radio.

**The SYSTEM boot task did not deliver a reachable Ollama.** Five minutes after
the machine woke:

| | |
|---|---|
| ICMP | replies, 0.655 ms |
| ARP / IPv6 NDP | `REACHABLE`, new link-local `fe80::897c:3cc7:6ff2:637e` |
| link | 2500 Mb/s |
| **TCP 11434** | **closed/filtered** |
| TCP 135, 139, 445, 3389, 22 | **all closed/filtered** |

The OS is plainly up — it is doing NDP and answering pings. **Every TCP port is
blocked while ICMP passes**, which points at the firewall rather than at Ollama:
a process that failed to start would leave one port shut, not six.

#### Closed 2026-09-20: it wakes cold and serves before anyone logs in

The chain works end to end. Measured from Venus against a genuinely powered-off
machine:

```
down          link 10 Mb/s, carrier up, ARP FAILED, no ICMP
magic packet  12 frames: 10.10.10.255 and 255.255.255.255, ports 9 and 7
t+30s         ICMP reply        link back to 2500 Mb/s
t+30s         GET /api/version  200 {"version":"0.34.2"}     <-- nobody logged in
```

And it is not merely listening — it is serving properly, on the GPU:

| pre-logon, from Venus | |
|---|---|
| models | `qwen3:14b`, `qwen2.5vl:7b` |
| `qwen3:14b` | `size_vram` 9.65 of 9.65 GB — **100% GPU** |
| throughput | **60.0 tok/s** |
| Kai's registry | `gaming-pc` **online at 4.1 ms** |

**Session-0 SYSTEM keeps the RX 9070 XT across a cold boot**, which was the
open question about this design and is now answered with a number rather than
an expectation.

What made it work was not a WARP setting — there is no Always On or auto-connect
toggle in that `warp-cli`, and no MDM config to edit. The lever was **stopping
WARP from running before logon at all**: service set to Manual, started at logon
by a SYSTEM scheduled task so no ACL change and no UAC prompt is needed. A
running-but-disconnected WARP installs no firewall (its log says *Firewall
unloaded / reset to defaults*), so the deny only ever existed while it was
auto-connecting and failing — exactly the boot window.

**The tailnet is still dark pre-logon, and that is not WARP.** `RESNET-PROTECTED`
is WPA2-Enterprise with user credentials, so the Wi-Fi does not associate until
someone logs in — the previous boot showed it coming up at +17.8 min, with logon.
Before that the machine has no internet at all.

That is worth stating plainly because it changes what the cable is for:

> **The direct link is not just the fast path to the satellite. Pre-logon it is
> the only path.** Every remote-wake scenario depends on it, and no amount of
> fixing Tailscale on that machine will change that while the dorm Wi-Fi needs a
> human to log in.

**WARP connected and Tailscale remain either/or**, and that is accepted rather
than solved. With WARP up, `tailscale netcheck` reports `UDP: false` and no IPv4
address, and the node goes offline and stays offline; the control plane is
reachable (TLS completes) and DERP probes pass, because those are HTTPS. It is
UDP, most likely the MASQUE tunnel. Excluding `100.64.0.0/10` does not help and
was never the problem — it is already an API default, along with `10.0.0.0/8`.

The trade is acceptable because **the direct link survives WARP connected** —
`10.10.10.2:11434` answered throughout. During a game the primary path to that
GPU works and only the fallback is down, which is a far smaller loss than the
month when the fallback was down permanently and nobody knew why.

#### It was Cloudflare WARP, and the boot task was innocent

Diagnosed on the Windows side the same evening. **Two guesses from this end were
wrong and are recorded as wrong**, because the right answer is more useful with
the wrong ones beside it:

| guessed here | actually |
|---|---|
| the link re-identified as **Public** | it is **Private** — `NetworkProfile` event 10002 logs *Category: Private* at boot +21 s |
| the rule was scoped to Private/Domain | it is already **`Profile: Any`**, so the proposed fix was a no-op |
| the boot task may not have fired | it fired **at boot +18 s**; `ollama.exe` started at **+21 s** |

The timeline settles the boot task completely:

```
11:58:34  boot
11:58:52  scheduled task 'Ollama Server' ran      (+18 s)
11:58:55  ollama.exe started                      (+21 s)
12:16:21  first interactive logon                 (+17.8 min)
```

Ollama had been listening for four and a half minutes when Venus's five-minute
test gave up. **The SYSTEM boot task design works exactly as intended.**

What blocked it was **Cloudflare WARP**, which is Always On and fail-closed.
From its own log at boot, with the tunnel still down:

```
firewall::change: Changing catch all policy Deny->Deny
firewall::change: Firewall disallow RFC1918 subnets     <-- 10.10.10.0/24
```

and at logon, exactly reversed:

```
firewall::change: Firewall allowing private IPs
```

**That also explains the signature that made no sense from Venus** — ICMP
replying while all six TCP ports were filtered. WARP filters at the WFP **ALE**
layers, which see TCP and UDP connections and do not see ICMP. A firewall that
blocks every TCP port but answers pings is not a misconfigured Windows profile;
it is a WFP callout driver. Worth recognising by shape next time.

So the machine is reachable only **after an interactive logon**, which is
directly opposed to the point of waking it remotely.

**And it explains a much older mystery.** [`network.md`](network.md) has said
since 2026-08-25 that `tailscaled` is not running on that machine, because the
tailnet address never answered. It is running. WARP was eating it — the tailnet
node came up within a minute of logon and dropped again. Two WireGuard-based
full-tunnel VPNs competing for system-wide capture on one host is the actual
fault, and it has cost this setup its only fallback path to the satellite for a
month.

WARP there is **consumer Free, `Switch Locked: false`** — not an org-managed
Zero Trust profile, so it is entirely changeable.

**One fix was tried and does not reach the problem.** `trusted ethernet enable`
looks right and is not: WARP decides "am I on an ethernet network?" from the
**primary** interface, the one carrying a default route. The direct link has no
gateway — deliberately, `never-default` — so it is never primary, and across the
whole boot-to-logon window WARP logged no primary interface at all. The same
missing-gateway fact behind the "unidentified network" reading defeats this fix
too. It should be reverted, because it would silently disable WARP on any real
ethernet network later.

~~**Wake-on-LAN did not wake it.**~~ — **resolved 2026-09-20.** It failed twice
from *sleep*, with carrier up at 2500 Mb/s, and the three candidate causes were
the adapter property, Fast Startup, and the MAC belonging to the Wi-Fi radio.
The MAC was eliminated first — it is the address answering ARP on this cable.
**Turning Fast Startup off fixed the rest**: from a full shutdown the machine
now wakes in 40 seconds. Details above.

It was worth fixing, because the right shape for a satellite is one that sleeps and is
woken on demand — and `control.kaiwenlab.com` on this host already describes
itself as *"system usage and wake-on-lan for every machine"*.

**Both halves are done, and Kai points at the direct address**:

```bash
KAI_NODES=gaming-pc=ollama@http://10.10.10.2:11434
KAI_VISION_BASE_URL=http://10.10.10.2:11434
```

Vision frames and model traffic no longer cross a router or a relay. Measured
after the switch: `nodes: 2, nodes_present: 2`; vision reads a text card exactly
in **1.47 s warm** while the 3080 holds steady at 10571 MiB.

**One consequence to notice rather than discover.** The satellite now probes at
4 ms instead of 28 ms, so the router prefers it for ordinary chat as well —
conversation has moved off the local GPU for the first time. Kai still does not
*depend* on it (with the machine off, chat answered locally in 0.58 s and
nothing failed), but the everyday path now runs through a machine that sleeps
and **cannot be woken remotely**. The 9070 XT is also the tighter card now:
`qwen3:14b` plus `qwen2.5vl:7b` is 15.13 GB of ~16 GB, leaving 0.87 GB, where
the 3080 has more room. See [`network.md`](network.md).

## Public and private stay apart

Unchanged, and worth restating because the two now live on one machine:

```
Internet  ──HTTPS──▶  public sites (kaiwenlab.com and friends, via Caddy)
Device    ──Tailscale──▶  Venus, the console, the private Kai API
```

The backend binds the tailnet address deliberately, so the socket is not on the
LAN interface at all and ufw is the second line of defence rather than the only
one. Public sites do not go behind Tailscale; private Kai does not come out from
behind it.

## At the dorm, measured 2026-09-20

The move happened. What the room actually provides, which item 13 of the
architecture note said to verify before buying anything:

| | |
|---|---|
| uplink | **Wi-Fi only in use** — `wlp90s0` on `RESNET-PROTECTED`; `enp88s0` has no cable and no carrier |
| Venus's address | `100.112.71.94/18`, gateway `100.112.64.1`, public `128.54.176.213` |
| the direct 2.5 GbE cable | **still up**, `kai-direct` survived the reboot, `10.10.10.1/24` |
| nearest DERP | `lax`, 33.7 ms (23 ms at the house) |
| the satellite | **online over the cable** — 0.345 ms, Ollama 0.34.2 at 100% GPU, 56.5 tok/s |

**No switch is needed, and none should be bought.** Venus reaches the internet
over Wi-Fi and reaches the gaming PC over the direct cable, which is the whole
architecture items 14–16 were weighing options for.

Two things the move broke or newly threatens, both written up in
[`network.md`](network.md):

- **Caddy came up with no network**, so every `kaiwenlab.com` host on Venus was
  refusing connections and ACME renewal was failing silently. Dorm Wi-Fi takes
  3m49s to associate; the Docker boot guard waits 90 s. Repaired by recreating
  the container; **it will recur on every reboot until the timeout is raised.**
- **UCSD's `100.112.64.0/18` is inside Tailscale's `100.64.0.0/10`.** Nothing
  collides today. Nothing guarantees it keeps not colliding.

## Before the dorm

Verified 2026-09-17: **a backup restores.** The newest archive extracts and
`memory.db` passes `pragma integrity_check` with 32 tables and 30 turns intact —
the first time restoration has been tested rather than assumed.

Still open, and most of it is not software:

| | |
|---|---|
| ~~the direct link~~ | **done 2026-09-20** — an address and a firewall rule at each end |
| the gaming PC | reachable on the cable; still needs Wi-Fi for its own internet |
| HTTPS | [`https.md`](https.md) — gates the browser microphone, and so gates voice |
| DHCP reservation | moot while the machine is off the LAN entirely |
| dorm networking | verify what the room actually provides before buying hardware |
| camera | there isn't one |
