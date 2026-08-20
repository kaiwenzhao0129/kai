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
(2026-08-20):

| | Dev VM | Ubuntu Host |
|---|---|---|
| Role | development only | always-on runtime |
| Virtualisation | KVM guest, Ubuntu 26.04 | bare metal |
| CPU / RAM | 6 vCPU / 9 GiB | i5-12600H, 32 GB DDR5 |
| Disk | 100 GB virtio (`/dev/vda2`) | 1 TB NVMe + ~5 TB HDD |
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
7. Docker / services
8. RTX 3080 + CUDA runtime
9. Local AI services
10. Gaming PC compute
11. Kai functionality

Do not jump to 9–11 while 2–8 are unbuilt.

## Known open items

- **VM → host SSH is blocked** by tailnet ACL: *"tailnet policy does not permit you
  to SSH as user kaiwen-work"*. Host storage, GPU and Docker state are therefore
  uninspected. Steps 2 and 6–8 are blocked on this.
- The ~5 TB HDD layout is undocumented. Do not partition or format anything.
- Host Docker, libvirt and always-on service configuration: unknown.

## Git conventions

`main` is the default branch. This scaffold was committed directly to it; from here
on, feature work goes on a branch and lands via pull request. Do not commit secrets,
large binaries, or runtime state.
