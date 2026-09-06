# Kai — Project Instructions

Kai is a local-first AI assistant. This file is the standing brief for any agent
working in this repository.

## The architecture in one sentence

**Ubuntu Host** = one always-on machine that is both where Kai is developed and
where it runs. It owns the RTX 3080 and the storage. **GitHub** = the gate between
the working copy and the deployed copy.

```
        Developer → Claude Code → git → GitHub → deploy.sh → runtime
```

Development and production are two separate directories on that one machine.
Source is edited in `~/kai/repos/kai`. The runtime serves `~/kai/app`, which is
only ever updated by `~/kai/deploy.sh`. **Do not edit `~/kai/app` directly** —
deploys overwrite it, and `deploy.sh` refuses to run while it is dirty.

## Where this repo runs

This repository is developed **and** deployed on the same Ubuntu host. Verified
state (2026-09-05):

| | Dev checkout | Runtime checkout |
|---|---|---|
| Path | `~/kai/repos/kai` | `~/kai/app` |
| Role | edit, test, commit, push | always-on runtime |
| Updated by | you, directly | `~/kai/deploy.sh` only |
| venv | own `.venv`, editable install | own `.venv`, editable install |
| Remote | HTTPS via the `gh` helper | `git@github-kai:` deploy key |

The host is bare metal: i5-12600H, 32 GB DDR5, 930 GB NVMe + 1.8 TB + 2.7 TB
HDDs, RTX 3080 12 GB (eGPU), Tailscale `100.68.170.10`
(`kaiwen-venus-series`). Both checkouts see the 3080; nothing needs passthrough
any more.

**Superseded: the Linux Dev VM.** Development used to happen in a KVM guest
(`ubuntu24.04`, 6 vCPU / 9 GiB, Tailscale `100.100.43.67`) that reached the host
through GitHub. That VM is being decommissioned and the host now does both jobs.
Anything below still describing a two-machine split is historical — read it as
provenance, not as current state.

## Compute targets

Two systems will eventually run AI work:

- **Mini PC / home server** — Kai runtime, light local models, services, APIs,
  databases, automation, always-on tasks. Owns the RTX 3080.
- **Gaming PC** — heavier models and compute-intensive jobs.

Kai should eventually be *configurable* to route work between them.

**The inspection this was gated on has been done** — corrected 2026-09-05. This
paragraph used to end *"It has not been"*; [`docs/network.md`](docs/network.md)
is that inspection, measured 2026-08-25, and it is committed next to this file.

What it found is the thing to carry forward: the two machines are **at different
premises** (public addresses `76.170.7.174` and `68.109.94.27`), so every byte
between them goes through a Tailscale relay in Los Angeles at **86-95 ms**, and
`tailscale status` usually reports the gaming PC offline. Nothing in software
turns two premises into one LAN.

So the gate is satisfied rather than reversed. Routing work to the second
machine is a deliberate choice for jobs where **nobody is waiting**, never a
default — which is exactly what Module 12's `Priority.QUALITY` expresses and
what Module 29 made reachable. A 90 ms floor before the first token is fine for
a nightly pass and wrong for a person mid-sentence.

## Workspace separation

Work and personal projects are kept in separate trees on this host:

```
~/work/repos/     ← employer projects (currently: sold-and-found)
~/kai/repos/kai   ← this repository (personal)
```

Both push through the same authenticated `gh` account, so **the account does not
distinguish work from personal — the path does.** Never copy credentials between
these trees. Never reuse a work credential here.

## Secrets

- Real values live in `.env`, which is gitignored. Commit `.env.example` with keys
  and empty values only.
- Never print an API key, token, or password into a terminal, a log, a commit
  message, or a code comment.
- The `._*` rule in `.gitignore` exists because macOS AppleDouble sidecars like
  `._.env.local` slip past a `.env.*` pattern. Do not remove it.

## Backups

GitHub is the source of truth for **code only**. Git is explicitly *not* a backup
for models, databases, large datasets, secrets, or runtime state — all of which are
gitignored. Those need a separate strategy on the host's HDD. It does not exist yet.

## Infrastructure change policy

Before touching GPU, VFIO/passthrough, disks, partitioning, filesystems, mounts,
boot config, kernel parameters, networking, firewall, Tailscale, VM CPU/RAM,
libvirt, Docker storage, databases, credentials, or production services — **stop**
and state: what you intend to change, why, what could break, how to reverse it, and
what you still need to know. Then ask.

Never guess at infrastructure. Inspect the live system (`lsblk`, `df -h`, `findmnt`,
`ip -4 addr`, `tailscale status`, `nvidia-smi`) rather than trusting any document,
including this one. Ask rather than assume.

## Build order

Infrastructure before features. Current priority:

1. Protect existing data
2. Reliable storage
3. Reliable networking
4. Reliable development environment
5. **Git/GitHub workflow ← we are here**
6. Runtime environment
7. Docker / services — *Docker + nvidia runtime already installed; unexercised*
8. RTX 3080 + CUDA runtime — *driver present, no CUDA toolkit*
9. Local AI services
10. Gaming PC compute
11. Kai functionality

Do not jump to 9–11 while 2–8 are unbuilt.

Feature work for item 11 is specified module-by-module in [`specs/`](specs/).
Those specs sequence *features*; this list sequences *infrastructure*. Each spec
carries a build-order gate naming the infrastructure it needs, so read the gate
before starting a module. Module 0 (foundation) needs none and can start now;
Module 5 (memory) must not start before a backup strategy exists.

## Runtime environment

Established 2026-08-21. Build-order steps 6-8 are done, and 9 is proven.

**One physical machine.** Development and runtime were always the same computer:
the dev VM was a KVM guest on this host and its gateway was the host's `virbr0`.
Retiring the VM returns its 9 GiB to the host and removes the last reason to
model them as two systems. GitHub is still the gate, but now between two
directories rather than two machines.

**Deployment.** `~/kai/app` pulls from GitHub over SSH with the deploy key
(`~/.ssh/kai_deploy`, SSH alias `github-kai`). The dev checkout pushes over HTTPS
through the `gh` credential helper.

**A `gh` token with `repo` scope now lives on this machine** (keyring, account
`kaiwenzhao0129`). This is the real cost of retiring the VM: the isolation that
used to keep push credentials off the runtime host is gone. The dev/runtime split
is now enforced by directory layout and by `deploy.sh`, not by a machine
boundary. Weigh that before adding anything else to this host's credentials.

| Path | Purpose |
|---|---|
| `~/kai/repos/kai` | dev checkout — **edit here**; own venv, own `.env` |
| `~/kai/app` | runtime checkout — **do not edit here**, deploys overwrite it |
| `~/kai/app/.venv` | venv, package installed editable |
| `~/kai/app/.env` | host config: `KAI_ENV=production`, data at `~/kai/data` |
| `~/kai/deploy.sh` | `git pull` → reinstall → run tests → report HEAD |
| `~/kai/data` | Kai's runtime data, on the NVMe |

`deploy.sh` refuses to run if the checkout has local modifications, which
enforces the "never edit runtime files on the host" rule mechanically rather
than by convention.

**Local AI.** Ollama runs as a Docker container using the pre-existing `nvidia`
runtime — no host packages, no sudo, removable with `docker rm -f ollama`.

- bound to `127.0.0.1:11434` only, never the LAN. The container sets
  `OLLAMA_HOST=0.0.0.0`, but Docker publishes the port to loopback only, so the
  effective binding is what this line says
- models on `/var/lib/ollama-models`, bind-mounted to `/root/.ollama` — **on the
  NVMe**, which is where they should be and where they already are
- `--restart unless-stopped`, so it survives reboot
- `OLLAMA_KEEP_ALIVE=-1` (resident indefinitely), `OLLAMA_FLASH_ATTENTION=1`,
  `OLLAMA_KV_CACHE_TYPE=q8_0`
- `qwen3:14b` (9.3 GB) pulled and verified; resident at 16384 context

**Measured performance.** Warm generation **75.6 tok/s**, 100% GPU. Resident at
16384 context, `qwen3:14b` holds **10.2 GB of 12 GB** VRAM.

**The eGPU link, measured 2026-08-28.** The enclosure is an ADT-Link UT3G
(ASMedia ASM2464PD) on **USB4, not Thunderbolt 4**. The USB4 link itself runs at
full spec — 2 lanes x 20 Gb/s each way, **40 Gb/s**, per
`/sys/bus/thunderbolt/devices/0-1`. Nothing there is degraded.

PCIe negotiates **gen 4 x2 = 3.94 GB/s**, and that is correct rather than a
fault: USB4 can only tunnel roughly 3.4-4 GB/s to PCIe, so a x4 link would carry
no more. A Thunderbolt 3 dock reaching the same speed reports it as gen3 x4 —
the same 3.94 GB/s with twice the lanes, because gen3 is half the per-lane rate.
So "x2" here is not the downgrade from "x4" it looks like. At idle the GPU
downtrains to gen 1 and returns to gen 4 under load; read the link *while*
something is moving data or the number is meaningless.

**Loading a model takes ~7 s, not ~50 s.** Measured 2026-08-28: 6.6 s to load
`qwen3:14b` at 16384 context, sustaining **~2.4 GB/s** inbound (peak 2,507 MB/s,
about 63% of theoretical — normal for USB4 PCIe tunnelling). The previous ~50 s
figure works out to ~190 MB/s, which is spinning-disk speed and consistent with
the models having lived on a HDD when it was taken; they are on the NVMe now.
**The link was never the bottleneck.** The long keep-alive is still worth having,
but it buys about seven seconds, not fifty.

Tradeoff worth knowing: a resident model holds ~10.2 GB of VRAM, and this machine
also runs Sunshine for game streaming. Lower `OLLAMA_KEEP_ALIVE` if the GPU is
wanted for games.

## Verified host inventory

Surveyed read-only from the dev VM over SSH, 2026-08-21. Re-verify rather than
trust this table; it is a snapshot, not a contract.

**Storage** — the "~5 TB HDD" is actually two separate disks:

| Device | Size | FS | Mount | State |
|---|---|---|---|---|
Re-checked 2026-08-28. **The device letters swapped since the first survey**, so
identify these by UUID and not by `sd?`:

| Device | Size | UUID prefix | Mount | State |
|---|---|---|---|---|
| `nvme0n1p2` | 930 GB | — | `/` | 123 GB used, 746 GB free (15%) |
| `nvme0n1p1` | 1 GB | — | `/boot/efi` | — |
| `sdb` (OOS2000G) | 1.8 TB | `c6b3cf71` | `/srv/ai` in fstab | **not mounted** |
| `sda` (HUS724030ALS641) | 2.7 TB | `f81ed801` | — | not mounted; Jellyfin's disk |

**`/srv/ai` is not a mount point.** The fstab entry names UUID `c6b3cf71` (the
1.8 TB disk) with `nofail`, and it is not mounting — `nofail` is doing its job of
hiding that at boot. So `/srv/ai` is an ordinary directory on the root NVMe
holding 40 KB: a leftover `models/` tree from before Ollama moved to
`/var/lib/ollama-models`.

**It was a trap, and it has been defused.** The host `.env` used to put
`KAI_DATA_DIR` at `/srv/ai/kai` — inside a directory that a disk is configured to
mount over. Nothing had been written there yet, but the moment that mount is
repaired the disk would mount *on top* and Kai's data would vanish behind it.
systemd had already warned about exactly this: *"Directory /srv/ai to mount over
is not empty, mounting anyway."*

**Changed 2026-08-28: `KAI_DATA_DIR=/home/kaiwen/kai/data`** — on the NVMe, and
not a mount point for anything. Verified by the entrypoint reporting it. The
previous `.env` is kept at `~/kai/app/.env.bak-20260828`.

## Which disk gets what

Decided 2026-08-28:

- **NVMe (`/`, 746 GB free) is the default.** It is the fast disk, and while
  there is room on it, hot data belongs there — Kai's runtime data, the Ollama
  models, Docker.
- **The 1.8 TB disk is available for AI use**, and is the destination for bulk
  that does not need NVMe speed: large or rarely-loaded model weights, datasets,
  images, archives. Move things there when the NVMe gets tight, not before.
- The 2.7 TB disk stays Jellyfin's. Out of scope, as below.

**Compute** — i5-12600H, 16 threads, 30 GiB RAM. RTX 3080 12 GB on driver 595.84.
No CUDA toolkit installed (`nvcc` absent, zero cuda/cudnn packages) — but that is
not required for containerised GPU work.

**Containers** — Docker 29.7.2, root at `/var/lib/docker` (on the NVMe, i.e. `/`).
`nvidia-container-toolkit` 1.20.0 is installed and `/etc/docker/daemon.json`
registers the `nvidia` runtime. 0 containers, 1 image. GPU-in-Docker is wired but
has never been exercised.

**Network** — Wi-Fi `wlp90s0` 10.168.168.239/24; Tailscale `100.68.170.10`;
`virbr0` 192.168.122.1/24; `docker0` 172.17.0.1/16. ufw active.

**Always-on services** — Sunshine (LizardByte) is an enabled user service listening
on `0.0.0.0` ports 47984/47989/47990/48010, for Moonlight remote desktop. The host
also runs a GNOME wallpaper stack (`wallpaperengine@waylandwe` extension driving
`linux-wallpaperengine`, with Waypaper wired in as its picker).

## Known open items

- **`sdb` (2.7 TB) belongs to Jellyfin, not to Kai.** It is out of scope for this
  project. Do not mount it, write to it, format it, or plan storage around it.
  (It was reformatted in error on 2026-08-21 during a disk cleanup; see the PR
  discussion. Treat it as Jellyfin's disk from here on.)
- **The host is on Wi-Fi, not ethernet.** For an always-on runtime intended to
  serve models to other machines, this is a reliability and throughput question
  that has not been considered.
- **Docker data and the Ollama models both live on `/`** (the 930 GB NVMe), not
  on either bulk disk. This is now the intended arrangement, not an accident —
  the NVMe is the fast disk and models belong there. 746 GB free, so there is
  room. Revisit only if that runs short.
- **Backups are explicitly declined** (owner decision, 2026-08-21). Git covers
  code only; models, databases, secrets and runtime state are gitignored and
  unprotected, and that is accepted. The consequence to be aware of: Kai's
  long-term memory is the one thing that cannot be regenerated from GitHub, so
  losing that disk means losing everything Kai has learned. Not a blocker — just
  a known, chosen risk.
- **Sunshine listens on all interfaces.** Given Tailscale is the access path,
  scoping it to `tailscale0` via ufw is the obvious hardening step.
- ~~The gaming PC's network/API architecture remains uninspected.~~ —
  **resolved 2026-08-25**, written up in `docs/network.md` and acted on by
  Module 29. It is at a different site, reachable only through a Los Angeles
  relay at 86-95 ms, and usually offline. Remote model execution is no longer
  gated; what remains true is that it is only sensible when nobody is waiting,
  and no remote node is configured on this host (`KAI_NODES` is unset).
- **The host is on Wi-Fi, not ethernet.** Already noted above; repeated here
  because it is the one unresolved property of an otherwise settled runtime.

### Resolved

- ~~Is the runtime the MS-01 or the Venus box?~~ — **resolved 2026-08-25.** They
  are the same machine. `kaiwen-venus-series` (100.68.170.10) reports Minisforum
  "Venus Series" / board AHWSA / vendor "Micro Computer (HK) Tech Limited" in DMI;
  the owner calls it the MS-01. The RTX 3080 is in an eGPU enclosure attached to
  it and stays there. The `ms-01-proxmox` tailnet node (100.111.209.52) is a
  separate, long-offline identity and is not involved. There is no second machine
  to survey, so nothing in `specs/model-stack.md` is provisional any more.
- ~~Ollama is not installed~~ — **resolved.** It runs containerised
  (`deploy/ollama.yml`, image `ollama/ollama`) on the `nvidia` runtime, listening
  on `127.0.0.1:11434`, serving `qwen3:14b` and `embeddinggemma:latest`, with the
  model held resident in VRAM.

- ~~VM → host SSH is blocked by tailnet ACL~~ — **moot as of 2026-09-05.** It was
  resolved 2026-08-21 (the ACL denied SSH as `kaiwen-work`; connecting as
  `kaiwen@100.68.170.10` worked), and with the dev VM retired there is no longer a
  VM→host hop at all. Build-order steps 2 and 6-8 are unblocked.

## Git conventions

`main` is the default branch. This scaffold was committed directly to it; from here
on, feature work goes on a branch and lands via pull request. Do not commit secrets,
large binaries, or runtime state.
