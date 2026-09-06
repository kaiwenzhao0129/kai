# The network between the machines

`CLAUDE.md` has said since the beginning: *do not implement remote model
execution until the real network/API architecture between these machines has
been inspected and written down.* This is that inspection, measured on
2026-08-25.

The short version: **the gaming PC is not on the same network as the runtime,
and the runtime cannot reach it directly.** Everything below follows from that.

## What is on the tailnet

| Tailnet IP | Name | OS | Role |
|---|---|---|---|
| `100.68.170.10` | `kaiwen-venus-series` | Linux | the runtime. Owns the RTX 3080 |
| `100.114.70.81` | `desktop-i5bam9i` | Windows | the gaming PC. RX 9070 XT, LM Studio |
| `100.100.43.67` | `kaiwen-work-…-q35-…` | Linux | ~~the development VM~~ — retired 2026-09-05; the node lingers on the tailnet and should be removed |
| `100.126.100.108` | `zhaos-macbook-air` | macOS | not part of Kai |

`ms-01-proxmox` no longer appears at all, which agrees with
`specs/model-stack.md`: it was a stale identity, not a machine.

## The two are at different sites

This is the fact that matters and it was not previously written down anywhere.

| | Venus | Gaming PC |
|---|---|---|
| LAN address | `10.168.168.239/24` | — |
| gateway | `10.168.168.1` (OpenWrt) | — |
| **public IP** | **`76.170.7.174`** | **`68.109.94.27`** |

Different public addresses mean different premises. The gaming PC is not a
machine on the other side of the room; it is a machine on the other side of the
internet, and no amount of configuration turns that into a LAN.

## Venus cannot reach it directly

```
$ tailscale ping 100.114.70.81            # from Venus
pong from desktop-i5bam9i via DERP(lax) in 90ms
pong from desktop-i5bam9i via DERP(lax) in 86ms
direct connection not established
```

Every byte between the runtime and the gaming PC goes through Tailscale's Los
Angeles relay. DERP is a fallback path meant to keep a connection alive while
NAT traversal is attempted, not a transport for bulk traffic.

**Venus is not the reason.** Its own NAT situation is as good as it gets:

```
UDP: true
IPv4: yes, 76.170.7.174:43229
MappingVariesByDestIP: false      # easy NAT
PortMapping: UPnP, NAT-PMP, PCP   # all three available
Nearest DERP: lax, 25ms
```

For comparison, the development VM *does* get a direct path to the gaming PC
(`68.109.94.27:41641`, 43 ms). So a direct path is possible in principle and is
failing between this specific pair — most likely on the gaming PC's side, or
because the machine was idle when the handshake was attempted.

## Latency, measured

| path | RTT |
|---|---|
| Venus → itself (LAN) | **1 ms** |
| dev VM → gaming PC (direct, WAN) | 43 ms |
| Venus → gaming PC (**DERP relay**) | **86-95 ms** |

90 ms is the floor before a single token is generated. For a batch job that is
irrelevant. For conversation it is most of the sub-second budget
`docs/companion-device.md` sets aside for the entire round trip.

## Nothing is listening anyway

From both Venus and the dev VM:

| port | service | state |
|---|---|---|
| 1234 | LM Studio | closed |
| 11434 | Ollama | closed |

LM Studio binds to localhost by default. Serving it to the tailnet requires
turning that on in its server settings — it has not been.

## What this means for Modules 11 and 12

**Module 11 (node registry) is buildable now and is more necessary than it
looked.** A second node that is at another site, reachable only by relay, and
currently serving nothing is precisely the case the module exists for: register
it, probe it, notice it is down, carry on without it. The interesting path was
never the happy one.

**Module 12 (routing) must not treat the gaming PC as a peer of the local GPU.**
Sending an interactive turn across a 90 ms relay to save a few seconds of local
inference is a bad trade. If work goes there at all it should be work that is
already slow and not interactive — a long batch, an overnight job, something
that does not fit in 12 GB.

The gate in `CLAUDE.md` is now satisfied for *inspection*. It is not an argument
that remote execution is a good idea; it is the measurement that says what it
would cost.

## To make the link good

Not done, and not Kai's to do — recorded so the options are written down.

1. **Get a direct path.** Check the gaming PC's own `tailscale netcheck`. If its
   NAT is hard or UDP is blocked, port-forwarding UDP 41641 to it, or enabling
   UPnP on its router, is the usual fix.
2. **Turn on LM Studio's network server** so anything is listening at all.
3. **Move the runtime off Wi-Fi.** Already an open question in `CLAUDE.md`, and
   it compounds with everything above.

Until (1) and (2), the gaming PC is a registered node that is permanently
offline, which is a perfectly good thing for Kai to know.
