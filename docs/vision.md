# Vision

The Phase 17 local status and privacy controls are documented in
[the local handoff](phase-17-local-handoff.md). `/vision/camera/live` exposes
enabled/paused/busy/stale/unavailable/unknown/ready with the last observation
time; `PUT /vision/camera/live` controls this process's optional monitor.
`GET /vision/workload` reports a definite busy/idle signal only when the
configured Gaming PC workload endpoint supplies one. A disabled camera never
starts observing because a status page was opened. No camera frame is stored.

Module 8. Kai understands images.

Specification: [`specs/08-vision.md`](../specs/08-vision.md). The last stub in
the codebase, deferred for a reason that expired entirely on 2026-09-14.

## Why it was deferred, and what changed

A vision model and `qwen3:14b` do not fit in 12 GB together, so describing an
image evicted the chat model and the next question loaded it back. First the
price fell: `specs/model-stack.md` said a swap cost ~50 s and that number was
wrong — it is ~7 s each way, measured twice ([`brain.md`](brain.md)).

Then the swap stopped happening at all. **A second machine joined the LAN on
2026-09-14** with an RX 9070 XT and 16 GB, holding nothing Kai needs resident,
1.9 ms away ([`network.md`](network.md)). `KAI_VISION_BASE_URL` sends the vision
model there:

```bash
KAI_VISION_MODEL=qwen2.5vl:7b                 # empty means Kai cannot see
KAI_VISION_BASE_URL=http://192.168.0.136:11434  # the second node's Ollama
```

That is the live configuration on this host. Kai can see, the 3080 never gives
up `qwen3:14b`, and the tradeoff this document spent its first version weighing
is simply not paid.

**It also makes seeing depend on a machine that sleeps.** A base URL is a pin,
not a choice: when the gaming PC dropped off the network at 22:40 the same
evening, `/chat/image` began answering

```
VisionError: cannot reach http://192.168.0.136:11434: No route to host
```

while ordinary chat carried on locally, undegraded. The message is honest and
names the machine, which is the right behaviour for a thing that is genuinely
unavailable — but the *pin* is what made it unavailable, and Module 12 now knows
better.

**The status code was wrong and is fixed.** That failure answered `422
Unprocessable Content`, which tells the caller their *image* was the problem and
sends them to debug a PNG while the actual fault is a computer in the next room
being asleep. `VisionUnavailableError` now separates the two: unreachable is
**503 with a hint that names the machine**, matching what `AdapterUnavailableError`
has always done for the chat backend, and a picture Kai genuinely cannot parse
is still 422. Asked for vision with that node asleep, the router answers
`qwen2.5vl:7b` on `local`, *"would load it over 10.5 GB"* — accepting the
eviction because a slow answer beats no answer, and saying so.

**Vision now has an optional transport fallback.** Set
`KAI_VISION_FALLBACK_BASE_URL` to the Gaming PC's Tailscale Ollama URL. Vision
tries the configured direct URL first, probes the path briefly, and uses
Tailscale after a connection failure. No route changes are made, and the model
must still be installed on the same Gaming PC service.

## What that changed, measured

Same 260x60 PNG reading `ERROR 504`, same model, same prompt — only the machine
it ran on is different:

| | `qwen2.5vl:7b` on the 3080 | `qwen2.5vl:7b` on the 9070 XT |
|---|---|---|
| first call | ~22 s | **8.2 s** |
| repeat call | ~14 s | **0.51 s** |
| `qwen3:14b` stays resident | no — evicted | **yes**, 10.41 GB throughout |
| ordinary chat straight after | **9.1 s** reload | **0.40 s**, no reload |

The residency row is the one that matters, exactly as it was when it read the
other way. Vision used to cost the chat model its place in VRAM; now it costs
nothing that a person can perceive, because it happens on a card that was idle.

`available: false` is still the ordinary state for a host with no second node,
and not a fault.

## Which model, measured

Both pulled onto the host and run against the same 260x60 PNG reading
`ERROR 504`:

| | `moondream` | `qwen2.5vl:7b` |
|---|---|---|
| size | 1.7 GB | 6.0 GB |
| reads `ERROR 504` as | `ersror` | **`ERROR 504`** |
| first call | ~20 s | ~22 s |
| repeat call | **1.8 s** | ~14 s |
| `qwen3:14b` stays resident | **yes** | **no — evicted** |
| chat reload after | none needed | **9.1 s** |

The size difference is not the interesting part; the residency is. `moondream`
at 1.7 GB sits alongside `qwen3:14b`'s 9.3 GB inside 12 GB, so a vision call
costs a load once and 1.8 s thereafter, and the chat model never moves.
`qwen2.5vl:7b` does not fit alongside it — the chat model is evicted, and the
next ordinary question pays 9.1 s to bring it back.

**So the honest recommendation depends on what you want it for.** For reading
text — the `detail="text"` case, and the one worth having — `moondream` is not
good enough: `ersror` is not a transcription. For "is there a person in this
photo", it is fine and effectively free.

`qwen2.5vl:7b` is the one to configure if vision is a real feature rather than a
check that the wiring works. It is what runs here now, and **on a second node
the objection to it disappears**: the price was that every picture cost the chat
model its place in VRAM, and a picture described on another card costs the 3080
nothing. Where there is only one GPU, the table above still decides — and
`moondream` is still the answer for "is there a person in this photo".

## Images are not kept

The bytes are read, described, and dropped. What survives is the description and
a 16-character content hash.

That is the whole of the spec's "respect privacy" as this module reads it. **A
vision system that retains every image it is shown is a surveillance archive
with a helpful interface**, and the retention is the part nobody notices until
it matters. The hash is enough to see that the same picture was described twice
and not enough to reconstruct it. The upload is not echoed back in the response
either.

If a caller wants the image kept, the caller keeps it. `source` records where it
came from so a description can say what it was looking at.

## Validated by content, never by name

```python
sniff(data)  # -> "png" | "jpeg" | "webp" | "gif" | None
```

A caller controls the filename and does not control the first eight bytes, so
`screenshot.png` containing a shell script is refused. This is not a security
boundary on its own — a decoder is what would be attacked — but claiming a
format the file does not have should not be free.

## Three ways in, because they answer different questions

```bash
curl -X POST localhost:8765/vision/describe \
  -d '{"image": "<base64>", "detail": "full", "source": "a screenshot"}'

curl -X POST localhost:8765/vision/describe-path \
  -d '{"path": "/srv/media/shot.png", "detail": "text"}'

curl -X POST localhost:8765/vision/camera \
  -d '{"detail": "brief", "prompt": "Is anyone in view?"}'
```

An upload is *"look at this"*, which is what a client holding an image needs. A
path is *"look at that file"*, which is what a run or a task needs — and it is
confined to `KAI_TOOLS_ALLOWED_PATHS`, the same list the file tools use. A
second list for vision would be a second thing to keep in step, and the first
time they disagreed one of them would be wrong.

`/vision/camera` is an explicit, on-demand capture: one request opens the local
V4L2 camera, reads one JPEG frame into memory, and sends it directly to the same
vision path. The frame is not written to disk or included in the response.
Configure the device and bounded capture settings with
`KAI_CAMERA_DEVICE`, `KAI_CAMERA_WIDTH`, `KAI_CAMERA_HEIGHT`, and
`KAI_CAMERA_TIMEOUT_S`. The endpoint returns 501 when no vision model is
configured and 503 when the camera or its capture utility is unavailable.

### Gaming PC gate and optional live recognition

Camera inference is pinned to the `gaming-pc` Ollama node. Camera requests fail
closed if that node, its configured model, or the PC workload monitor is
unavailable; they never fall back to the Venus GPU. The monitor keeps
foreground process names private. The active Windows input desktop is checked
separately: locked or unverified session state protects PC inference. Known
photo/video editors also protect inference. Generic foreground/fullscreen
signals are diagnostic; fresh whole-card external GPU telemetry decides
admission. The web app and Venus chat remain available while the PC is busy or
offline.
The monitor rechecks the PC every five seconds and unloads only the vision model
after a workload begins, freeing its VRAM without stopping the separate chat
model. It pauses when the Windows session is locked or workload state is
unknown.

`KAI_CAMERA_WORKLOAD_URL` names the monitor endpoint on the Gaming PC. If
`KAI_CAMERA_LIVE_ENABLED=true`, Kai captures one frame immediately and then at
`KAI_CAMERA_INTERVAL_S` (minimum 30 seconds, default 60) only while the PC
reports idle and its Ollama API confirms the configured vision model is present.
`GET /vision/camera/live` returns the current gate state and latest brief text.
Frames are discarded after each request; only that latest text is kept in
process memory and it disappears when Kai restarts. The live monitor is off by
default. Install the PC monitor with
`deploy/windows/install-kai-camera-workload.ps1` from an elevated PowerShell
window (it adds one inbound rule limited to Venus's tailnet IP), then set
`KAI_CAMERA_WORKLOAD_URL`, `KAI_CAMERA_LIVE_ENABLED=true`, and
`KAI_CAMERA_INTERVAL_S` on Venus to enable it. `KAI_NODES` must explicitly use
`gaming-pc[vision-only]=ollama@URL`, with the same reachable URL as
`KAI_VISION_BASE_URL`; startup and the validator reject unscoped, non-Ollama,
or mismatched nodes. The detector starts at Windows user logon; while logged
out or locked it reports unavailable/busy, so camera analysis stays paused.
On Venus, run `python3 deploy/validate-camera-workload.py` to check these
environment settings, the workload endpoint, Gaming PC Ollama model presence,
and the direct 2.5 GbE route/link independently from Tailscale. The diagnostic
is read-only; a down direct link is reported as a warning while camera gate
configuration failures return a nonzero status. Vision requests can use the
optional `KAI_VISION_FALLBACK_BASE_URL` when the direct link drops.
The validator retries transient probes three times by default and can retry
longer with `--retries N --retry-delay SECONDS`. If a configured service URL
uses `KAI_GAMING_PC_DIRECT_HOST`, it also tries the same URL through
`KAI_GAMING_PC_TAILSCALE_HOST` (defaults to the Gaming PC's current tailnet IP,
`100.114.70.81`); update that setting if the PC's tailnet address changes. A
failed direct-link speed check remains a warning when the configured camera
checks still succeed.

If the workload URL times out, the state is unavailable, never idle. Phase 18
adds an optional `gaming-pc[vision-deep]` role only when
`KAI_DEEP_THINK_ENABLED=true`; the same camera workload gate remains required,
and ordinary chat still cannot route to that node. The deployed `vision-only`
role remains the default.

To upgrade the existing Windows workload task, use an **elevated Windows
PowerShell** session in a clean checkout of the intended revision. The
installer owns `C:\ProgramData\Kai\kai-camera-workload.ps1` and the `Kai Camera
Workload Status` scheduled task; do not copy over that installed file directly.
It checks the existing Venus-only firewall scope and refuses a mismatch rather
than widening or recreating the rule. It backs up the installed script and
exports the task XML to a timestamped directory under
`C:\ProgramData\Kai\backups\`, verifies the script hash and XML, stops the old
task, installs the checked-in script, preserves the task's existing principal,
trigger and restart settings, then starts it. Before
running, inspect the exact Git diff and confirm the task still points to that
ProgramData script:

```powershell
git status --short
git diff HEAD~1 HEAD -- deploy/windows src/kai/backend/camera_monitor.py src/kai/backend/fleet.py
Get-ScheduledTask -TaskName 'Kai Camera Workload Status' | Select-Object -ExpandProperty Actions
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy\windows\install-kai-camera-workload.ps1 -PreflightOnly
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy\windows\install-kai-camera-workload.ps1
```

The installer accepts `-GpuThresholdPercent` (default `10`),
`-SettleSeconds` (default `15`), and `-YieldSeconds` (default `3`) and writes
them into the existing scheduled task action. Its default does **not** assert
model-server exclusivity. `-ModelServerExclusiveToKai` must be used only after
the Ollama service and model runner are confirmed dedicated to Kai; a shared
instance cannot be distinguished by Windows process counters alone. Inspect
the resulting action before starting the task. Keep the port, bind address,
allowed client, and firewall scope unchanged.

The task binds only its configured Gaming PC Tailscale address and accepts only
Venus's Tailscale address. A temporarily absent bind address is retried for at
most 12 attempts at five-second intervals; a port conflict fails immediately.
Startup-only messages go to `C:\ProgramData\Kai\workload-startup.log` (rotated
at 256 KiB) and contain no foreground application names. Task Scheduler's
three one-minute restarts remain a separate bounded recovery path. Check that
the task is Running and that port 11435 listens on the expected address, then
verify `/status` **from Venus**. Report only `busy`, the GPU fields, and the
unavailable reason; do not log `app` or other private activity details.

The proposed GPU-sharing monitor samples in a background job and atomically
writes a timestamped, privacy-filtered cache. `/status` reads only that cache.
It rejects samples older than 12 seconds or from another task instance. It
does not report foreground application names. For the RX 9070 XT, Windows GPU
Engine process counters are matched by adapter LUID; known Ollama processes and
their descendants are excluded from **external** utilization. The total and
external percentages are separate. Because a shared Ollama instance could
also serve non-Kai requests, active model-server GPU use remains unattributable
and blocks admission by default. The optional `-ModelServerExclusiveToKai`
task argument may be used only after verifying that the endpoint and model
runner are dedicated to Kai; the installer does not assert that ownership.
If attribution, GPU counters, CPU, or RAM
cannot be read, admission fails closed. Below 10% external GPU use must persist
for 15 seconds before new work is eligible; at or above 10% blocks immediately
and requests a safe model yield after 3 seconds. A positively identified locked
session or photo/video editing app, or CPU/RAM pressure, also requests yield
after that interval. Generic foreground detection does not override fresh GPU
telemetry. These are task
parameters, not guesses about live GPU load. A sampling gap over 10 seconds
resets the settling window; two isolated low samples do not prove continuous
availability. The monitor's diagnostic
`-CheckOnly` path keeps its fast busy shortcut and is not an admission signal.

The backend requires a fresh sample with explicit `gpu_eligible=true` and
process attribution before vision or optional Deep Think admission. A monitor
upgrade must precede a backend upgrade, or the PC deliberately stays gated.
The authenticated Console and read-only chat tool show sample age and reason;
the bearer-token-only Stop AI control blocks new PC work and unloads only Kai's
configured vision model after active work finishes. Deep Think already requests
`keep_alive=0` for its explicit remote turn. Camera observation stays under its
separate persisted user control. VRAM capacity is reported when DXGI provides
it; VRAM usage and FPS remain unsupported until a reliable source is verified.

If the upgrade regresses, stop the task and restore the exact backup directory
printed by the installer from an elevated PowerShell session:

```powershell
$backup = 'C:\ProgramData\Kai\backups\workload-YYYYMMDD-HHMMSS' # replace with printed path
Stop-ScheduledTask -TaskName 'Kai Camera Workload Status'
Copy-Item -LiteralPath (Join-Path $backup 'kai-camera-workload.ps1') -Destination 'C:\ProgramData\Kai\kai-camera-workload.ps1' -Force
Register-ScheduledTask -TaskName 'Kai Camera Workload Status' -Xml (Get-Content -LiteralPath (Join-Path $backup 'task.xml') -Raw) -Force
Start-ScheduledTask -TaskName 'Kai Camera Workload Status'
```

The firewall rule is not changed during this rollback. If the update also
changed Venus code, revert that Git revision on `main` and use the documented
`~/kai/deploy.sh` gate to restore the previous backend; do not edit
`~/kai/app` directly.

To remove the PC detector entirely, run elevated PowerShell:

```powershell
Unregister-ScheduledTask -TaskName "Kai Camera Workload Status" -Confirm:$false
Remove-NetFirewallRule -DisplayName "Kai Camera Workload Status from Venus"
Remove-Item "$env:ProgramData\Kai\kai-camera-workload.ps1"
```

## Three detail levels

| | |
|---|---|
| `brief` | one sentence — what a notification or a log line needs |
| `full` | subject, setting, anything legible |
| `text` | only the words, verbatim — the screenshot case |

Every prompt ends by telling the model what to do when it cannot tell. A vision
model asked to describe something will describe it whether or not it can see it,
and `text` says so twice: **a confident wrong transcription of an invoice is
worse than `[unreadable]`.**

`prompt` overrides the built-in one, which is how a caller asks a specific
question — *"which of these is the error?"* — instead of getting a general
description and reading it themselves.

## The model is replaceable

The spec asks for that in as many words, so `kai/vision` never learns that
Ollama exists. It takes a `Describer` callable — bytes, format, prompt — exactly
as memory takes a summariser and the diary takes a writer. `backend/app.py`
wires one in.

`vision/ollama.py` is deliberately not in `brain/adapters/`. The brain's adapter
turns *conversations* into completions and carries a context budget, a
keep-alive policy and a tool schema; none of that applies to handing over one
picture and one question. Sharing the class would mean every vision call
inheriting a conversation's machinery and every brain call carrying an `images`
field that is almost always empty.

### The keep-alive was wrong

It asked for `keep_alive: 0` — unload immediately — on the reasoning that *"a
vision model held in VRAM is the chat model evicted"*.

**That reasoning is backwards.** `keep_alive` does not prevent an eviction: the
eviction happens when the vision model *loads*. All it controls is whether the
model lingers afterwards, by which point the chat model has already gone if it
was going to.

What `0` actually bought was a full reload on every call. Measured against
`moondream` on the host, three consecutive descriptions:

```
keep_alive=0     22.2s  20.8s  22.3s
keep_alive=5m    20.0s   1.8s   1.8s
```

And `qwen3:14b` stayed resident throughout — 9.3 GB and 1.1 GB fit in 12 GB
together. A small vision model **coexists**, and unloading it after every call
paid twenty seconds for nothing.

Five minutes rather than `-1`, because a large vision model *does* displace the
chat model and holding one indefinitely for a question asked once is the
opposite mistake. `KAI_VISION_KEEP_ALIVE=0` restores the old behaviour on a card
too small to hold both.

## What this does not do

- **No decision making, memory, or actions.** It returns a description. What
  that means, and whether anything should happen because of it, belongs to
  whoever asked — the spec is explicit and so is the module.
- **No storage.** See above.
- **No screen capture.** Kai does not take screenshots of its own accord; it
  describes an image somebody hands it. Watching a screen unprompted is a
  different module and a much larger decision.
- **No face recognition.** The spec lists it under future features. Identifying
  people in photographs is a capability with a different set of consequences
  from describing them, and it should be chosen deliberately rather than
  arriving as a side effect of a vision model being present.

## Kai can use it too

Module 8 shipped an API and no tool, so a *client* could ask Kai to describe a
picture and Kai could not do it for itself. An orchestrator step saying "read the
error in this screenshot" had no way to.

```
describe_image(path, detail="text", question=None)   # READ
```

`READ`, and that is not a formality: describing an image touches no byte of the
file and writes nothing, and the picture is dropped once described. The model
swap it costs is a performance question, not a permission one.

It is registered **only when a vision model is configured**. A `describe_image`
that always answers "no vision model is configured" is noise in the registry —
and after Module 14 it is noise occupying one of the twelve slots a prompt gets
offered.

Failures come back as a refused `Result` rather than an exception: a wrong path
or an unsupported format is something the model can read and act on, not
something that should end a run.

## Routing

Module 11 already discovers a `vision` capability from what a node reports, and
Module 12 already has a `VISION` task kind that requires it. Until now nothing
provided one. A node serving a vision-capable model will be picked for vision
work without further wiring.
# Phase 8 queue and telemetry

Ollama vision requests now enter a bounded single-worker queue. Camera capture
does not wait for inference, and only one camera frame may be pending at a
time. Fleet telemetry reports `vision_queue_latency_ms` as the measured time
between enqueue and inference start; `vision_inference_latency_ms` remains the
model execution duration. A full queue returns a retryable unavailable error.
