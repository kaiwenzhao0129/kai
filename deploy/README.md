# deploy

Host infrastructure that Kai depends on but does not contain.

Everything here runs on the **Ubuntu host**, never in the dev VM — the VM has no
GPU by design (see `CLAUDE.md`).

## Why this directory exists

Kai's Python configuration and the servers it talks to are coupled, and until
now that coupling lived only in one machine's shell history. The sharpest case:
`DEFAULT_BRAIN_CONTEXT` is 16384, which is fast *only* if Ollama runs with a
quantized KV cache. Start the container without it and nothing breaks — Kai
just becomes four times slower, silently, with the cause invisible from inside
the application.

A constant in `config.py` that depends on an environment variable on another
machine is a constant that will eventually be wrong. Putting the container
definition in the repository, next to the code that assumes it, is the cheapest
fix: the assumption is now reviewable in the same diff as the thing assuming it.

## Ollama

### The restart policy cannot bring it back

`ollama.yml` sets `restart: unless-stopped`, and that is correct and
insufficient. Measured on the host after the eGPU was absent at boot:

```
policy=unless-stopped  restarts=0
dockerd: CDI device injection failed: unresolvable CDI devices nvidia.com/gpu=all
```

`restarts=0` is the diagnosis. A restart policy restarts a container that *ran
and exited*; this one never starts, because with no NVIDIA device on the bus CDI
cannot resolve `nvidia.com/gpu=all` and creation fails. Docker has nothing to
restart, so it does not try.

So recovery needs something outside Docker:

```bash
sudo install -m 755 deploy/kai-ollama-watchdog.sh /usr/local/bin/
sudo cp deploy/kai-ollama-watchdog.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now kai-ollama-watchdog.timer
```

The script goes to `/usr/local/bin` rather than running out of the checkout,
because this runs as root and root must not execute a file a non-root user can
edit.

### The Wi-Fi watchdog

The dorm Wi-Fi can rejoin with IPv6 and no IPv4 lease, and NetworkManager used
to leave it that way indefinitely (`docs/network.md`, *The Wi-Fi loses its
lease*). The connection settings now fix the cause; this is the backstop. A
**user** unit — `nmcli` may control the network as this user, so no root:

```bash
install -D -m 755 deploy/kai-wifi-watchdog.sh ~/.local/bin/kai-wifi-watchdog.sh
mkdir -p ~/.config/systemd/user
cp deploy/kai-wifi-watchdog.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now kai-wifi-watchdog.timer
```

`journalctl -t kai-wifi-watchdog` shows every time it acted. Decisions
are pinned in `tests/test_wifi_watchdog.py`.

It answers two questions once a minute, and they are not the same question:

| | fault | action |
|---|---|---|
| is it running? | the eGPU was absent at boot, so it never started | `docker start` |
| is it on the GPU? | the container lost its device cgroup and fell back | `docker restart` |

The second was added on 2026-09-03, after the liveness-only version ran every
sixty seconds for **three days** beside a container that was up, healthy by
every measure it took, and serving every request from the CPU at a fortieth of
the speed. `docker start` on a running container is a no-op, so it did nothing
— correctly, 4320 times.

A restart only happens when `ollama ps` reports `100% CPU`, the GPU is idle,
**and both have held for two minutes**. That last condition is not caution for
its own sake: a model *load* looks exactly like the fault. Changing `num_ctx`
forces a reload, and while it runs `ollama ps` reports 100% CPU with nothing yet
on the GPU. On 2026-09-03 an earlier version of this script ticked mid-load,
restarted the container, and killed an in-flight request 72 seconds in. A load
takes 7–25 s here, so it cannot survive the window; a real fallback is still
fixed inside three minutes, and nothing about that is urgent — the speed check
needs two ticks to notice one at all.

The rest of the guard: A busy card underneath a CPU fallback means the model genuinely does not
fit, which no restart will change; and a partial spill (`91%/9% CPU/GPU`, which
is what `embeddinggemma` does when `qwen3:14b` at a 16384 context holds 10 GB
of 12) is a capacity decision for a human, not a fault. There is a 15-minute
cooldown so a restart that did not help cannot become a restart every minute.

The decision matrix is tested — `tests/test_watchdog.py` runs the script against
stub `nvidia-smi` and `docker`. Worth the trouble: the previous version was
three lines that looked obviously correct.

It does **not** fix the eGPU dropping — that happened twice on 2026-08-29 and is
a hardware question. It makes the recovery automatic rather than manual, which
is the part that cost 25 hours the first time, because nobody knew to run
`docker start`.

The other half of that 25 hours was nobody being told. Set `KAI_OUTBOUND_CHANNELS`
and `KAI_NTFY_TOPIC` and the existing `self-check` task starts reporting an
unanswering model within a minute — see [`docs/outbound.md`](../docs/outbound.md).
Worth having even with the watchdog: it recovers what it can, and a failure it
cannot recover from is exactly the one you want to hear about.


```bash
docker compose -f deploy/ollama.yml up -d
```

The model store defaults to `/var/lib/ollama-models` and must be on solid-state
storage. Override for a machine laid out differently:

```bash
KAI_OLLAMA_MODELS=/path/to/models docker compose -f deploy/ollama.yml up -d
```

Verify it came up with the settings that matter:

```bash
curl -s http://127.0.0.1:11434/api/tags | python3 -m json.tool
nvidia-smi --query-gpu=memory.used,memory.total --format=csv
```

With `qwen3:14b` resident at 16384 context, expect roughly **10.2 GB** of the
12 GB card in use. Around 10.9 GB means the KV cache is not quantized — the
container is running without `OLLAMA_KV_CACHE_TYPE=q8_0`, and throughput will
be about a quarter of what it should be.

### The container-recovery guard

At the dorm the Wi-Fi takes ~4 minutes to associate, and when dockerd starts
first, Caddy - which publishes on the tailnet address - comes up `Up` with no
network (`docs/network.md`, *Caddy boots before the tailnet*).
`tailscale-online` waits 300 s for the address; this recreates whatever landed
without it once the address exists, the same `--force-recreate` that fixed it
by hand. A **user** unit - this user is in the `docker` group, so no root:

```bash
install -D -m 755 deploy/kai-container-recover.sh ~/.local/bin/kai-container-recover.sh
mkdir -p ~/.config/systemd/user
cp deploy/kai-container-recover.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now kai-container-recover.timer
```

`journalctl -t kai-container-recover` shows every time it acted; a healthy
boot logs nothing. Decisions are pinned in `tests/test_container_recover.py`.

| | fault | action |
|---|---|---|
| running with **no network**, not `host`/`none` | started before the address | `docker compose up -d --force-recreate <service>` |
| exited with *cannot assign requested address*, restart policy set | a failed start, which Docker never retries | `docker start` |

Both wait for `tailscale0` to hold an IPv4 address first - recreating before
then would land it broken again. A container stopped on purpose matches
neither row and is left alone.

## The backend

`deploy.sh` installs the code and runs its tests. It does not *run* Kai, and
nothing else did either — the host sat with every module deployed and no process
serving any of them.

```bash
cp deploy/kai-backend.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now kai-backend
```

```bash
systemctl --user is-active kai-backend
curl -s http://127.0.0.1:8765/health
```

A **user** unit, not a system one: it matches the host's other always-on
services, and there is no passwordless sudo there anyway. That only works
because lingering is enabled — check it, because without it a user unit dies
with the session and an "always-on" runtime quietly stops being one:

```bash
loginctl show-user "$USER" -p Linger      # want: Linger=yes
```

The bind stays on loopback. `load_config()` refuses to start on a routable
address without `KAI_AUTH_TOKEN`, so opening it to the tailnet for the Pi or
another machine is a deliberate two-part change, not a single edit that silently
exposes an unauthenticated model endpoint.

### Optional Venus Compose deployment

The backend can also run as a container while keeping the same `.env`. Its
scheduler and memory consolidation worker stay in that one process; SQLite
files stay in the existing host data directory mounted into the container. This avoids a second
scheduler racing the task store or loading another copy of the model.
Set `KAI_HOST_DATA_DIR`, `KAI_HOST_UID`, and `KAI_HOST_GID` in `.env` to the
existing Venus data directory and its owner before starting Compose. The
example values match the current `kaiwen` host layout; keep these aligned with
the user that owns the deployed SQLite files.

```bash
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml ps
```

This file targets Linux on Venus and uses host networking for local model
services and the direct Gaming PC route. Stop the systemd backend before using
Compose so both processes do not open the same SQLite databases or port.

### The hardening, and the three options that will break it

`ProtectSystem=strict` mounts the filesystem read-only and `ReadWritePaths`
opens exactly one directory: Kai's data. That is worth more than it looks after
Module 6. `KAI_TOOLS_ALLOWED_PATHS` is honoured by the built-in file tools
*because they choose to be*, and `docs/skills.md` states plainly that a loaded
skill is under no such obligation. This unit makes the kernel refuse what the
application merely declines to do.

`ProtectKernelTunables`, `ProtectKernelModules` and `ProtectControlGroups` are
deliberately absent. Adding them does not harden the service, it stops it:

```
Main PID: 595643 (code=exited, status=218/CAPABILITIES)
```

They need capabilities the per-user systemd manager does not have. They are
system-unit options, and in a user unit they are a startup failure wearing the
costume of a stricter sandbox.

### No `Environment=` lines, on purpose

Configuration comes from `~/kai/app/.env`, which `config.py` locates from its
own path rather than the working directory. A setting duplicated into the unit
would be a second place to change it and a first place to forget.

## Backups

`~/kai/data` holds the one thing GitHub does not carry: Kai's memory database.
Everything else on this host can be rebuilt from a clone and a deploy.

`kai-backup.sh` writes a timestamped, gzipped snapshot to `/srv/ai/backups`
nightly at 03:30, keeping the newest 14.

### Why not rsync

The backend keeps `memory.db` open in WAL mode, roughly ten file descriptors at
any moment. `cp` and `rsync` copy the `.db`, `-wal` and `-shm` files at three
different instants, and the result restores as a corrupt database — usually
without saying so. The script hands each database to SQLite's own backup API
instead, which is built to snapshot a live writer, then runs
`PRAGMA integrity_check` on the copy before archiving it. The `-wal` and `-shm`
sidecars are skipped on purpose: they are already folded into that snapshot.

### The same-filesystem guard

The script refuses to run if the destination sits on the same filesystem as the
data. `/srv/ai` is an ordinary directory on the root NVMe whenever the 1.8 TB
disk is not mounted, so without this check a backup would run, report success,
and file the copy on the disk it exists to survive the loss of.

This is not hypothetical. `srv-ai.mount` was cleanly unmounted on 2026-08-30 at
11:25 and stayed down for six days with nothing noticing. If a run fails with
*"on the same filesystem"*, the disk is not mounted:

```
sudo systemctl start srv-ai.mount
```

### Installing

```
systemctl --user enable --now kai-backup.timer
systemctl --user start kai-backup.service   # run once now
journalctl --user -u kai-backup -n 20
```

The units are user units, and `Linger=yes` is set for `kaiwen`, so the timer
runs when nobody is logged in. `ProtectSystem=strict` makes `/srv` read-only,
which is why the service names `/srv/ai/backups` in `ReadWritePaths=`.

### Noticing when it stops

The script fails loudly and correctly when the disk is not mounted. It fails
into a journal, though, and the reason this section exists is that `/srv/ai`
was unmounted by hand and stayed down for six days while nothing said so.

So set `KAI_BACKUP_DEST` in Kai's `.env` as well as relying on the script's own
default:

```
KAI_BACKUP_DEST=/srv/ai/backups
```

That switches on the `backup-recent` self-check, which runs every 30 minutes
with the others and appears on `/console` and `/observability`. It fails if the
directory is gone — the shape a missing mount takes — or if the newest archive
is more than `KAI_BACKUP_MAX_AGE_HOURS` old, 48 by default, which is two missed
nights rather than one. **Unset, it skips**: a missing directory is only a
failure once somebody has said backups are expected here.

### Restoring

```
tar -xzf /srv/ai/backups/kai-data-YYYYmmdd-HHMMSS.tar.gz -C /tmp/restore
```

Stop the backend before putting a database back, or it will be writing to the
file you are replacing.

Verified by hand on 2026-09-07 against `kai-data-20260907-033413.tar.gz`:
extracts to a single `memory.db`, `PRAGMA integrity_check` returns `ok`, and
all 26 tables are present and populated. A backup nobody has ever restored is a
hypothesis, not a backup.

### What this does not protect against

Both disks are in this one machine. A backup on `/srv/ai` survives a lost NVMe,
a bad migration, and a deleted file; it does not survive theft, fire, or a PSU
that takes the drives with it. Off-machine replication is the obvious next step
and is not built.

## The desktop notification bridge

`kai-notifications.service` reads the session bus and forwards desktop
notifications to `POST /events`, so Kai can see what the machine was already
telling you — Discord, Signal, mail, calendar, anything KDE Connect mirrors
from a phone. No credentials, no third-party API, no GPU cost.

It is a **user** unit and it belongs to the graphical session, because that is
where the session bus is. Always-on hardware is not always-logged-in: at the
login screen it starts, finds no bus, and says so.

```
sudo apt install python3-dbus python3-gi      # system packages, not wheels
cp deploy/kai-notifications.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now kai-notifications
```

### Two allowlists, and both start empty

Nothing is forwarded until you name it, in **both** places, and they guard
different things:

| | where | guards |
|---|---|---|
| `KAI_NOTIFY_APPS` | the unit | which applications may leave your desktop |
| `KAI_EVENT_PRODUCERS` | `~/kai/app/.env` | which producers Kai will accept from |

The first matters most: this process can see a password manager's notifications
and a bank's. Find what your desktop actually calls each application — which is
not what you would guess, and differs again between Flatpak, Snap and packaged
builds of the same program:

```
dbus-monitor "interface='org.freedesktop.Notifications'"
```

Until `KAI_EVENT_PRODUCERS` contains `notifications`, the backend answers 403
and the bridge logs which variable to set. That is the ordinary first-run
experience rather than a fault.

### Why this section exists

The unit, the module, the allowlists and the prompt-injection handling were all
built and none of it was written down here — so the only way to discover any of
it was to read `deploy/` and guess. Worse, the unit pinned
`KAI_BACKEND_URL=http://127.0.0.1:8765`, which stopped existing the day the
backend bound the tailnet address, and because it was an *override* it beat the
config that had the right answer. The bridge now follows the deployment.

## The deploy script

`deploy.sh` now lives here — the "separate change" the previous version of this
section said was worth making. It pulls `origin/main` into `~/kai/app`,
reinstalls the editable package, runs the tests, **restarts the backend**, and
reports the new HEAD. It refuses to run against a dirty checkout, which is the
rule that keeps the host running pushed code rather than someone's working tree.

The restart is not optional. `pip install -e` updates the files on disk, but the
long-running backend keeps the old modules in memory until it is restarted, so
without it a code deploy prints "deployed" for code that is not yet live — which
is exactly how a `node-present` fix looked deployed on 2026-09-24 while the
backend still ran the old check. It restarts only when the service is already
running (a deploy should not start a service that was deliberately stopped) and
waits for it to come back, because the unit cannot bind until `tailscale0` has
an address.

Install it to the host with `cp deploy/deploy.sh ~/kai/deploy.sh` — it runs from
`~/kai/`, one level above this checkout.

`KAI_TEST_SCOPE=phase18` selects the console, Deep Think, vision, camera,
configuration, routing, authentication, and conversation-continuity tests for
the Phase 18 rollout. The default remains the full suite. Set
`KAI_SKIP_WARMUP=1` for a code-only rollout that does not issue model or voice
warm-up requests.
