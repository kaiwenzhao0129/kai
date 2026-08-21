# Kai — Project Instructions

Kai is a local-first AI assistant. This file is the standing brief for any agent
working in this repository.

## The architecture in one sentence

**Ubuntu Host** = the always-on computer that actually runs Kai and owns the RTX 3080
and the storage. **Linux Dev VM** = the isolated graphical environment where coding,
Claude Code, GitHub and Vercel live. **GitHub** = the bridge between the two.

```
        Developer → Dev VM → Claude Code → git → GitHub → Ubuntu Host → runtime
```

Source code is modified in the VM. The host runs the tested, deployed version.
Do not edit runtime files on the host directly.

## Where this repo runs

This repository is developed **inside the development VM**. Verified state
(2026-08-21):

| | Dev VM | Ubuntu Host |
|---|---|---|
| Role | development only | always-on runtime |
| Virtualisation | KVM guest, Ubuntu 26.04 | bare metal |
| CPU / RAM | 6 vCPU / 9 GiB | i5-12600H, 32 GB DDR5 |
| Disk | 100 GB virtio (`/dev/vda2`) | 930 GB NVMe + 1.8 TB + 2.7 TB HDDs |
| GPU | virtio 1.0 (display only) | RTX 3080 12 GB (eGPU) |
| Tailscale | `100.100.43.67` | `100.68.170.10` (`kaiwen-venus-series`) |

The VM has **no NVIDIA device and no CUDA**, by design. Do not configure GPU
passthrough. Anything needing the 3080 belongs on the host.

## Compute targets

Two systems will eventually run AI work:

- **Mini PC / home server** — Kai runtime, light local models, services, APIs,
  databases, automation, always-on tasks. Owns the RTX 3080.
- **Gaming PC** — heavier models and compute-intensive jobs.

Kai should eventually be *configurable* to route work between them. **Do not
implement remote model execution** until the real network/API architecture between
these machines has been inspected and written down. It has not been.

## Workspace separation

Work and personal projects are kept in separate trees on this VM:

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

## Verified host inventory

Surveyed read-only from the dev VM over SSH, 2026-08-21. Re-verify rather than
trust this table; it is a snapshot, not a contract.

**Storage** — the "~5 TB HDD" is actually two separate disks:

| Device | Size | FS | Mount | State |
|---|---|---|---|---|
| `nvme0n1p2` | 930 GB | ext4 | `/` | 78 GB used, 792 GB free (9%) |
| `nvme0n1p1` | 1 GB | vfat | `/boot/efi` | — |
| `sda` (OOS2000G) | 1.8 TB | ext4 | `/srv/ai` | in fstab (`nofail`), effectively empty (56 KB) |
| `sdb` (HUS724030ALS641) | 2.7 TB | ext4 | **not mounted** | not in fstab; contents unknown |

`/srv/ai` already has an intended layout: `cache/`, `datasets/`, `embeddings/`,
plus older `Archive/`, `Concerts/`, `Music/` directories that are empty.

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

- **`sdb` (2.7 TB) is unmounted and its contents are unknown.** It has an ext4
  filesystem (UUID `33217e68-2378-48d4-a686-f3809ef530a3`) but no fstab entry.
  Do not partition, format, or add it to fstab. Determining what is on it needs a
  deliberate read-only mount, which is an infrastructure change — ask first.
- **The host is on Wi-Fi, not ethernet.** For an always-on runtime intended to
  serve models to other machines, this is a reliability and throughput question
  that has not been considered.
- **Docker data lives on `/`** (the 930 GB NVMe), not on either bulk disk. Model
  images are large; this will need a decision before step 9.
- **No backup strategy exists.** Git covers code only. Models, databases, secrets
  and runtime state are gitignored and unprotected. Build-order item 1 ("protect
  existing data") is still unbuilt, and `/srv/ai` is currently empty — so this is
  cheap to fix *now* and expensive later.
- **Sunshine listens on all interfaces.** Given Tailscale is the access path,
  scoping it to `tailscale0` via ufw is the obvious hardening step.
- The gaming PC's network/API architecture remains uninspected. Item 10 stays
  blocked, as does any remote model execution.
- **The planning notes assume hardware this host does not have** — 64 GB RAM and
  an MS-01 workstation. The host is a Minisforum "Venus Series" with 32 GB. The
  `ms-01-proxmox` tailnet node exists but has been offline for weeks. Decide
  whether Kai's long-term home is this box or the MS-01, and say so here.
- Ollama is not installed. Containerised GPU inference is wired
  (`nvidia-container-toolkit` + `nvidia` runtime) but never exercised.

### Resolved

- ~~VM → host SSH is blocked by tailnet ACL~~ — **resolved 2026-08-21.** The ACL
  denies SSH *as user `kaiwen-work`*; connecting as `kaiwen@100.68.170.10` from the
  dev VM works. Note that Tailscale SSH periodically requires re-authorisation via
  a browser check, which will interrupt long sessions. Build-order steps 2 and 6-8
  are unblocked.

## Git conventions

`main` is the default branch. This scaffold was committed directly to it; from here
on, feature work goes on a branch and lands via pull request. Do not commit secrets,
large binaries, or runtime state.
