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
| camera | **none** — `/dev/video*` matches nothing |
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

So the link is physically right and functionally absent, and the machine at the
other end is currently unreachable by any route. Finishing it needs an address
at each end — a static pair on a small private subnet — and the Windows side is
not this repository's to configure. Until then `KAI_NODES` names an address that
cannot resolve to anything.

**When it is finished, point Kai at the direct address rather than the LAN one.**
That is the entire reason the cable exists: vision frames and model traffic
should not cross the router.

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

## Before the dorm

Verified 2026-09-17: **a backup restores.** The newest archive extracts and
`memory.db` passes `pragma integrity_check` with 32 tables and 30 turns intact —
the first time restoration has been tested rather than assumed.

Still open, and most of it is not software:

| | |
|---|---|
| the direct link | an address at each end |
| the gaming PC | no path at all until then; give it Wi-Fi for internet |
| HTTPS | [`https.md`](https.md) — gates the browser microphone, and so gates voice |
| DHCP reservation | moot while the machine is off the LAN entirely |
| dorm networking | verify what the room actually provides before buying hardware |
| camera | there isn't one |
