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

**Two machines, not three — decided 2026-09-17.** A dedicated always-on box for
the camera, microphone, touch display and companion was planned and is
cancelled; Venus takes that role too. Measured detail in
[`docs/machines.md`](docs/machines.md), which is the file to read before making
a hardware decision.

- **Venus** — Kai's physical home. Runtime, services, senses and face. Its
  **RTX 3080 is a scarce AI resource** (10.48 of 12 GB already resident), and
  its **integrated GPU** — verified present and driven by `i915` — renders the
  companion, the display and the UI. The companion does not get the 3080
  because the 3080 exists.
- **Gaming PC** — an optional compute satellite for heavy vision, larger models
  and experiments. **Kai must run completely without it**, which was verified on
  2026-09-17 while the machine was unreachable: brain available, 0 checks
  failing, chat answering in 0.21 s.

Kai routes work between them by capability, residency and displacement
([`docs/router.md`](docs/router.md)).

**The inspection this was gated on has been done** — corrected 2026-09-05,
and **re-measured 2026-09-14 after the mini PC was moved**.
[`docs/network.md`](docs/network.md) is that inspection and is committed next to
this file; read it rather than this summary.

**Both machines are in a UCSD dorm room, as of 2026-09-20**, joined by a
direct 2.5 GbE cable and nothing else:

| | Venus | Gaming PC |
|---|---|---|
| internet | Wi-Fi `wlp90s0` on `RESNET-PROTECTED`, `100.112.71.94/18` | its own Wi-Fi |
| direct link | `enp89s0`, `10.10.10.1/24`, `never-default` (NM profile `kai-direct`) | `10.10.10.2/24`, no gateway |
| tailnet | `100.68.170.10` | `desktop-i5bam9i`, up after logon only |

**0.345 ms** across the cable. `enp88s0` has no cable at the dorm. Measured in
[`docs/network.md`](docs/network.md) under *Re-measured 2026-09-20, at UCSD*,
and in [`docs/machines.md`](docs/machines.md) under *At the dorm*.

The history, kept because other documents reason from it: on 2026-08-25 the
machines were at different premises, 86-95 ms apart through a Tailscale relay
(the basis for Modules 11, 12 and 29); from 2026-09-14 to the move they were on
one house LAN at `192.168.0.63` / `192.168.0.136`. **Any `192.168.0.x` address
in this repository is a house measurement, not current state.**

**The satellite serves over the cable.** Ollama 0.34.2 on the gaming PC, bound
to `0.0.0.0:11434` with the Windows Firewall rule `Ollama-from-Venus` admitting
only `10.10.10.1`, serving `qwen3:14b` at **100% GPU** on the RX 9070 XT
(56.5-60 tok/s, verified from Venus). Kai is configured for it:

```
KAI_NODES=gaming-pc=ollama@http://10.10.10.2:11434
KAI_VISION_BASE_URL=http://10.10.10.2:11434
```

It first answered on 2026-09-14 at `192.168.0.136`; it moved to the cable on
2026-09-20.

**It wakes on demand and serves before anyone logs in** — closed 2026-09-20.
Wake-on-LAN works now that Fast Startup is off (magic packet → answering in
~30-40 s); Ollama runs from a SYSTEM boot task, not the Startup folder. What had
blocked it pre-logon was **Cloudflare WARP**, Always On and fail-closed, which
denies RFC1918 traffic while it is failing to connect — ICMP answers, every TCP
port is filtered. WARP's service is now Manual and started at logon. Before
logon the cable is the *only* path to that machine: its Wi-Fi is
WPA2-Enterprise with user credentials and does not associate until someone
logs in.

**Chat now routes there.** The satellite probes at ~4 ms, so the router prefers
it for ordinary conversation — the first time chat has left the 3080. Kai does
not depend on it: with the machine off, chat answered locally in 0.58 s and
nothing failed.

`ollama`, not `lm-studio`: `brain.adapters.PROVIDERS` is `("ollama", "echo")`,
so an LM Studio node would be probed and never called. `/status` reports
`nodes: 2, nodes_present: 2` — two online nodes for the first time.

**It bought something the same evening: sight.** `qwen2.5vl:7b` now runs on the
second node (`KAI_VISION_BASE_URL`), so Kai describes an image in 0.51 s on a
repeat call while the 3080 keeps `qwen3:14b` resident throughout — where doing
it locally evicted the chat model and charged 9.1 s to bring it back.

Note *which* use paid off. A larger chat model over there would have competed
with one that already answers in 2 ms; vision added what Kai could not do at
all, on a card that was idle. When considering what else to put on that machine,
prefer the work this one cannot do over the work it already does well.

**Superseded 2026-09-24, by Phase C: the satellite cannot serve at all.** The
three claims above are history, not current state. Kept rather than deleted,
because what went wrong is the useful part.

`POST /api/generate` for `qwen3:14b` returns 500 — *"error starting
llama-server: llama-server binary not found"* — and `/api/ps` is empty. **Not
vision-specific**: the chat model fails identically. The cause is on disk:
`…\Programs\Ollama\lib\` holds a stray `Ollama.lnk` where `lib\ollama\` and
its runner binaries should be, and `lib` was last written **2026-09-22 21:10**,
five minutes after that boot. The 14 GB of models are intact.

So: it is **not** serving `qwen3:14b` at 56.5-60 tok/s; chat is **not** routing
there — C4's QUALITY request chose `local`, *"already holding it"*, which is the
router being right rather than wrong; and vision (C5) fails outright.

**The reinstall is blocked, and by something worth knowing.** `winget upgrade`
fails `0x8a15005e`, *"the server certificate did not match any of the expected
values"*, because **Norton 360 intercepts TLS on this machine** — the certificate
for `cdn.winget.microsoft.com` is issued by *"Norton Web/Mail Shield Root …
generated by Norton Antivirus for SSL/TLS scanning"*. Norton Antivirus, Firewall,
Tools and **VPN** all run here, so this box has three VPN stacks counting WARP and
Tailscale. Whether Norton also removed `lib\ollama\` is **unproven** — no
quarantine record was found in its logs — but it is the standing suspect, and a
folder exclusion is probably needed before any reinstall sticks. Changing
antivirus settings is a person's decision, not an agent's.

**Phase C verdicts:** C1 pass · C2 pass (0.204 ms, and TCP 11434 succeeds, which
is what failed on 2026-09-17) · C3 pass *nominally* · C4 **fail** · C5 **fail** ·
C6 pass on the rule, fail on the observability · C7 pass, recovery in ~150 s
without a restart.

**And the finding that outlives the fault: presence is not ability.** `/status`
reported `nodes: 2, nodes_present: 2` and **all nine checks stayed `pass`** for a
full day while half the fleet could not run a model. `node-present` asks only
that *at least one* node answers, and the probe proves the **API responds** — not
that it can generate. Kai cannot presently tell "serving" from "answering
metadata", which is the one thing a second node exists to do. Relatedly,
`nodes_present` lags reality by up to five minutes: during C6 it read `2/2` while
the satellite was firewalled off, then `1/2` after it came back.
**`POST /nodes/refresh`** ("Probe them now") exists and should be used in a test
rather than waiting on the timer.

**Resolved the same day — the satellite serves again.** The runner was gone
because **Norton** was on this machine: it intercepted TLS (which is what broke
`winget` with `0x8a15005e`) and was the standing suspect for deleting
`llama-server.exe`. The user uninstalled Norton; the winget certificate went
back to genuine Microsoft, `winget upgrade Ollama.Ollama` installed 0.34.4 with
a verified hash, and `lib\ollama\llama-server.exe` returned and **persists**
(Windows Defender leaves it alone). The satellite now generates `qwen3:14b` at
~62 tok/s and loads `qwen2.5vl:7b`, both resident on the RX 9070 XT. **C5 now
passes through Kai**: `/chat/image` answered "A red circle." via `qwen2.5vl:7b`
in 5.8 s while Venus's 3080 kept `qwen3:14b` resident — the model-swap-free
vision split this repo was designed around, finally demonstrated end to end.

So the earlier claims of `qwen3:14b` at 56.5-60 tok/s on the satellite are true
again, and vision on the idle card is real. What does **not** revert is the
`node-present` finding: it happened to be reporting a serving node this time,
but only by luck — the check still proves the API answers, not that it can
generate. That is a check to sharpen (an existing seam, not a new module), not a
thing this fix closed.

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

1. Protect existing data — *backups run nightly since 2026-09-05*
2. Reliable storage
3. Reliable networking — *at UCSD since 2026-09-20: Venus on dorm Wi-Fi, the
   gaming PC on a direct 2.5 GbE cable. The Wi-Fi's slow boot is an open item;
   its post-roam lease loss was fixed 2026-09-27 (`docs/network.md`, *The Wi-Fi
   loses its lease*: 5 GHz only, `ipv4.may-fail no`, `kai-wifi-watchdog`)*
4. Reliable development environment
5. Git/GitHub workflow
6. Runtime environment
7. Docker / services — *Docker + nvidia runtime installed and exercised: Ollama,
   Caddy, Jellyfin and two others run as containers*
8. RTX 3080 + CUDA runtime — *driver 595.84; no CUDA toolkit, and containerised
   GPU work does not need one*
9. Local AI services
10. Gaming PC compute — *first node live 2026-09-14: Ollama on an RX 9070 XT,
    registered and online; on the direct link, with Wake-on-LAN, since 2026-09-20*
11. **Kai functionality ← we are here**

Do not jump to 9–11 while 2–8 are unbuilt.

**The marker moved on 2026-09-14**, having sat at item 5 long after it stopped
being true — `README.md` had already said the order was "at its last item" while
this list said otherwise, which is how a summary rots: not by being wrong at
once, but by two documents disagreeing and neither being read beside the other.
Items 1-10 are done or continuously maintained. Item 11 has been the real work
since v1.

### What we are doing next

**Read [`specs/phase-5.md`](specs/phase-5.md) before starting anything**, then
[`docs/audit-2026-09-18.md`](docs/audit-2026-09-18.md). Phase 5 — *Kai v1.1:
Character Integration* — is the current plan and succeeds
[`specs/phase-4.md`](specs/phase-4.md). Its first rule: **do not build Module
38.** Thirty-eight modules (0-37) exist; the work is making them one character.

**Hardware verification is done — 2026-09-23.** Phase A passes 8/8, and Phase B's
acceptance pair **both hold**, which is the result the audit insists on: one
without the other is the wrong answer. The `unit` row needed fixing first, because
it asked the *system* manager about a *user* unit and so reported FAIL against a
backend answering in 0.03 s. **Phase C and D1 have since been done** — see
*Where Phase 5 stands* below. The two probes are still the first thing to run
on Venus:

```bash
./deploy/daily-life.py verify     # Phase A: is this a working Kai at all?
./deploy/daily-life.py ask        # Phase B: does it know how it is, without obsessing?
```

Then the satellite (Phase C: pull its power mid-chat, bring it back), then voice
→ vision → companion → a day of living with it (Phase D). The audit's last
section lists each row and what it must not become: no new module, no second
anything, no refactor.

### Where Phase 5 stands — 2026-09-28

**Done**

- **Phase C, the satellite** — C1-C7 pass (verdicts above). The finding that
  outlived it, *presence is not ability*, is closed: since #166 `node-present`
  makes the loaded model **generate**, not just answer `/api/tags`. Since #167
  it asks at the context the model is already loaded with, so the half-hourly
  check no longer reloads `qwen3:14b` at 4096 (it cost ~7 s of the next
  message). #166 also stops chat being routed to a vision model: the router
  sorts avoided capabilities first.
- **D1, voice — both directions.**
  - Listening: `/` is served over HTTPS by `tailscale serve` on `:8443`, which
    is what the browser microphone needs for `/chat/voice`.
  - Speaking (#164): `POST /speech/say`, one sentence at a time while the reply
    streams, with lip-sync driven by the audio itself.
  - Since #170 the voice is **GPT-SoVITS**, cloned from a 4.3 s line in
    `~/kai/sovits/sovits_data/ref/`. The container is at `~/kai/sovits`, **not
    in git**, and its README is the setup doc. Piper stays behind it, so a dead
    container changes her voice and never silences her.
  - #171 fixed Japanese replies (they were read as English) and merges one-
    to three-word lines, which garbled most.
  - Numbers and knobs are in `docs/speech.md`.
- **The 3D companion is the face on `/`** (#157-#162), and its **wardrobe** is
  outfit *sets* built from the Booth packs (#168, #169). The converter is
  `tools/wardrobe/` and the output is in `~/kai/avatar/avatars/manuka/sets/`.
- **The dorm Wi-Fi keeps IPv4 after a roam** (#165): `docs/network.md`.

**Measured 2026-09-28, and why the voice stays on the CPU.** The same lines
were run both ways, with the chat model resident:

| | CPU (as deployed) | the 3080, fp16 |
|---|---|---|
| voice | **1.5× realtime**; ~1-2 s to her first sentence | **does not run**: the weights fail to load with 378 MB free, and every request errors `KeyError: 'default'` |
| `qwen3:14b` | 74.5 tok/s, 100% GPU | unchanged, but only because SoVITS failed |

**Re-measured the same day, more carefully** (`docs/speech.md`, *The 3080,
re-measured*). With the embedder moved off the card, SoVITS does fit *beside an
already-loaded* `qwen3:14b`: 7.2× realtime, chat unchanged. But the chat model
loaded *after* it, as on any reboot, splits onto the CPU at **26.7 tok/s**, and
no check notices, because `brain-answers-quickly`'s floor is 10. So the voice
stays on the CPU. `deploy/gpu-bench.sh --reload` is the test to re-run.

The card has ~1.65 GB free beside `qwen3:14b` at 16k context, and SoVITS needs
more. Moving it there means making room: a smaller context, or a quantised KV
cache. That is a change to the chat model, so it is a person's decision. The
compose file takes `SOVITS_DEVICE=cuda SOVITS_HALF=true` for when there is room.
On the CPU, `start-api.sh` must pass `-fp`: api.py switches to fp16 whenever it
can *see* a card, and fp16 on the CPU took 45 s a line.

**The owner's v1.1 brief — 2026-09-29** (15 items; #186-#197):

- **Her voice rules are data, not code**: `~/kai/data/personality.toml`
  (custom_instructions, 8000-char cap since #186). Tested against the owner's
  transcript with `/tmp/voice_test2.py` on a dev copy before going live;
  backups `personality.toml.bak-2026-09-29*`. qwen3:14b copies example lines
  word for word - an example becomes the literal reply.
- **Sampling** in `.env`: temperature 0.7, top_p 0.85, repeat_penalty 1.15.
- **Uncensored model: tested and rejected.** `huihui_ai/qwen3-abliterated:14b-v2`
  is still pulled (9 GB) but not used: same speed (76 tok/s), and it broke the
  hard limits - sexual content about a real person, agreeing to "pretend" to be
  the owner's ex. Abliteration removes refusal wholesale; prompts did not put
  the necessary ones back.
- **Every turn now carries** the clock with the part of day, `KAI_LOCATION`,
  her last two days of diary, and pinned knowledge (`KAI_KNOWLEDGE_PINNED`,
  the owner's entity #1) - #187, #196. `<annoyed>`/`<concerned>` (#188); idle
  rhythm by mood and a 360° wardrobe turn (#192); `read_site` (#191) and the
  signed `webhook` channel (#190), both inert until configured.
- **`speak_up`** (#193): she speaks first, only from a task a person wrote,
  only her own state in the prompt, only on her page. An `on_event` task on
  `sat_down` is the presence greeting - verified with a simulated event; it
  waits on a camera and something to post it. Mood voice clips (#194) wait on
  recordings in `sovits_data/moods/`.
- **Forgetting sticks** (#195): a forgotten memory's conversations are listed
  in `forgotten_sources` and never re-distilled - before, deleted memories came
  back within the hour.
- **Restarts with a page open** took 90 s and ended in SIGKILL (the page's
  `/device/stream` held uvicorn); `timeout_graceful_shutdown=5` (#197).
- **Infrastructure**: ufw enabled with *allow* defaults, Sunshine denied on
  `wlp90s0` (verified: rules 1-2 deny first); `kai-container-recover.timer`
  (#189) installed as a user unit.
- **Vision over the cable, verified**: `/chat/image` answered via
  `qwen2.5vl:7b` on the satellite in 9 s while the 3080 held qwen3:14b at the
  same 10,533 MiB throughout.

**Phase 6 - the owner's four tracks, 2026-09-30** (#199-#208). The brief is at
`~/kai/briefs/phase-6-brief.md` on Venus.

- **Uncensored mode** (#200-#203): `KAI_BRAIN_ADULT_MODEL`, a switch on the
  home page. The hard limits are checked *before* the uncensored model runs -
  rules (`adult.backstop`), then the model as a one-word judge - and a turn
  over a limit gets a written line and no model call: told not to, the model
  wrote it anyway. The mode's note sits in the context block next to the
  message (in the system prompt it lost to recalled summaries), quotes her last
  openings back as "already said", and the model is sampled with
  `repeat_window=1024`. The router never picks that model by itself
  (`Selector(reserved=)`). See `backend/adult.py`.
- **Track 1** (#204): `/console` has a compute strip fed by `GET /nodes/compute`
  (card memory, what each machine holds, loading/answering, routes;
  `KAI_NODE_LABELS` names the machines). The wardrobe has a relationship
  dropdown - `PUT /personality/relationships/{friend|assistant|partner}` swaps
  one sentence of the profile and nothing else.
- **Track 2** (#205): a new conversation distils the ones before it at once
  (`KAI_MEMORY_DISTIL_ON_CLOSE`), idle is 30 s, and a conversation that carries
  on after its summary is read again. Mood has a strength that halves per
  feeling (`personality/mood.py` `HALF_LIFE`), survives restarts in
  `data/mood.json`, and `<neutral>` lets go of half.
- **Track 3** (#206): `avatar/body.js` - click her head for a pat
  (`POST /device/touch`), motions walk/sit/stand/closer/back from a marker in
  her reply (`KAI_BACKEND_MOTION`) or the wardrobe's Move row, four more scenes
  and `auto`. Procedural unless a clip is listed in `~/kai/avatar/clips/index.json`;
  **the clip loader is untested** (no Mixamo/VRMA file existed). Manuka is VRM
  0.x, so leg axes are flipped (`s.fwd`). `docs/embodiment.md`.
- **Track 4** (#207): `calendar_events` / `calendar_add_event` (WRITE) /
  `calendar_delete_event` (DANGEROUS), `domain_status`, `dns_records`,
  `dns_set_record` (DANGEROUS). `KAI_TOOLS_DANGEROUS` is now actually read.
  Google Calendar (OAuth, the app published External with a Web client) and
  Cloudflare were connected and read live on 2026-10-01; neither delete nor
  `dns_set_record` is allow-listed. `docs/outside-tools.md`.
- **The model spells markers its own way, and differently each run**: bare
  `Relaxed`, `Relaxed.`, `Relaxed You...`, `closer` on its own line, a marker
  per generation in a tool turn. `backend/mood.py` strips all of those; when a
  new one shows up in her text, add it there with a test.
- **GitHub Actions has been blocked by billing since 2026-09-30**; #199-#216
  were merged on the local gate (ruff, format, mypy, the full suite) and
  `deploy.sh`'s own test run.

**After Phase 6, 2026-09-30 to 10-01** (#209-#216)

- **Uncensored mode runs on Rocinante 12B v1.1** (`rocinante:12b-v1.1`,
  Q4_K_M; its GGUF has no chat template, so a ChatML one was added by hand)
  with a separate checker, `qwen3:4b-instruct` (`KAI_BRAIN_ADULT_JUDGE`). A
  roleplay model answered "OK" to nearly every limit message, so it cannot
  judge itself. The plain `qwen3:4b` tag is the always-thinking model and is
  useless as a judge. `KAI_BRAIN_ADULT_TEMPERATURE=0.7`,
  `KAI_BRAIN_ADULT_REPEAT_PENALTY=1.1`; the uncensored window is 8192 so both
  sit on the 3080 (#210).
- **The hard limits** (`adult.py`): rules first (`backstop`: sexual words beside
  a name, an age, a grade; being asked to *be* someone young; playing a
  relative or a named person), then `SCREEN`, then for a REAL or PRETEND
  verdict one narrow yes/no question (`confirmed`) where only a plain NO clears
  it, and never when a sexual word is in plain sight (#210, #215). Measured on
  `/tmp/judge_battery.py` (65 messages): 0 false refusals, 0 let through.
  **The owner asked twice for an off switch for the checker; it was declined -
  it is what keeps sexual content away from minors. Do not build one.**
- **Honesty in uncensored mode**: a lookup ("what's on my calendar?") is
  answered with a written line when tools are off and by the everyday model
  when they are on; the uncensored model is never handed tools (#210).
- **Her text**: `Stripper(loose=True)` for the roleplay model removes any stray
  tag mid-reply; an action between asterisks moves her, for both models (#210,
  #216).
- **Background jobs wait** while she is in an uncensored conversation
  (`adult.ACTIVITY`, 15 min): the diary and the advisor would swap the models
  back under the next message. Memory distils with the uncensored model at its
  own 8192 window (#214). The console's "Ask for advice" still swaps - it uses
  the everyday model on purpose.
- **Outbound connections try IPv4 first** (`kai.net`, `KAI_PREFER_IPV4`):
  Venus's Wi-Fi hands out IPv6 it does not route, Python waited out every
  timeout on it, and the calendar tool died at the 30 s limit (#212).
- **Gmail, read-only, several accounts** (`gmail_search`, `gmail_read`;
  `KAI_GMAIL_ACCOUNTS=name=refresh_token,...`, scope `gmail.readonly`, the
  calendar's OAuth client). "personal" is connected (#213).
- **Hands** (#216): wave, point, clap, heart, shrug, stretch, pick up, put down,
  drink - `avatar/gestures.js`, the Hands row, `device.GESTURES`. She knows
  when she is seated or holding something (`Device.body_context`).
  `docs/embodiment.md`.
- **The gaming PC's Ollama** runs as SYSTEM from the hidden "Ollama Server"
  task, so its tray app's auto-update always fails and its rollback deletes
  the engine files (vision was down 2026-09-30 07:40 to 10-01). Reinstall only
  from a truly elevated window; the installer log's "User privileges: None"
  means it was not.
- **Her voice stays on the CPU** (the owner's choice, 2026-10-01): SoVITS at
  1.3-1.5x realtime with rare dips, which is what `voice-keeps-up` flapping
  means. A worked-out alternative, if asked: the RX 9070 XT through AMD's native
  Windows ROCm 7.2 PyTorch.

**Open**

- **D2 vision** — the on-demand `/vision/camera` path is deployed and verified
  end to end with PC-hosted `qwen2.5vl:7b` over Tailscale (2026-10-05); frames
  are transient. A 2026-10-06 follow-up adds strict `gaming-pc`-only routing,
  a Windows foreground workload gate, and optional 60-second live descriptions
  that pause for editing/GPU-heavy apps and unload only the vision model. The
  code is on `feat/camera-workload-governor`; the PC workload endpoint and
  runtime enablement still need installation/deployment after review. The web
  and Venus chat remain available when the PC is off.
- **D3 companion** — a person watching it on the touch display while a real
  turn changes the mood.
- **D4 growth** — a day of living with it: `daily-life.py snapshot`, then diff.
- **Persona-scoped preferences, Track C (2026-09-28, spec §7): done.**
  - `memories.persona_id`, NULL = shared. Only preferences can be scoped.
  - Recall shows shared memories plus the speaking persona's own; Kai herself
    sees shared only.
  - Distilling labels the character's lines and lets the model mark
    `only_with` preferences.
  - A preference reached under two personas is widened to shared.
- **Wardrobe round 4 (2026-09-29).**
  - Cut-outs work: MToon keeps its own `alphaTest` uniform, which a cloned
    material left at 0, so no garment was ever cut out (the Succubus tattoo
    drew as a solid pink block). `outfits.js` syncs it.
  - `texture_variants`: a variant per loose colour texture (Today bikini's 11;
    its three prefabs differ only in normal maps). `material_variants` now
    swaps only the colour slots, and `material_skip` leaves one out (Quest
    Gear's Glass) - Quest Gear and its hat have the pack's 7 colours.
  - `sheen` bakes lilToon's reflection colour in (Itazura's purple4 and red
    read as black without it); `tone` lights one colourway a step down
    (Itazura's white). `default_variant` picks the first one worn.
  - Quest Gear covers the chest only: its belly is bare, and sunk it was a hole.
  - The console's "Talk to Kai" goes to `/`, and chat and diary link back.
- **Wardrobe round 3 (2026-09-28).**
  - Outfits are Draco-compressed and keep only shape keys a variant uses
    (Alluring 12.8 MB -> 1.7 MB). `KAI_WARDROBE_DRACO=0` builds uncompressed
    for a page older than the decoder - the output dir is the live one.
  - Material slots the FBX names generically pair metal to the smallest part
    (Punk corset's two styles had the same shirt).
  - `reparent` moves cloth bones onto the arm (Quest Gear sleeves), `offset`
    moves an accessory (the hat), `covers` per piece replaced torso shrinks
    that sank bare collarbones (Manukaji 2, Itazura).
  - Softer lights (key 0.9, ambient 0.45): light colourways stopped clipping
    to white.
  - Saved looks per set: `avatar/wardrobe/presets.js` (`registerField` adds a
    field), stored by `/wardrobe/presets` in `data/wardrobe_presets.json`.
  - The home page frames waist up; "full body" in its links shows head to
    toe (`KaiAvatar.setFraming`).
  - Rin's voice is Kai's default (`sovits_data/ref`); the demo `rin` package
    moved to `~/kai/personas-archive/`.
- **Wardrobe batch 2 (2026-09-28).** 35 new Booth packs unpacked on Venus
  (`unpack.py`/`metas.py` now skip packs already done).
  - Built 10 outfit sets (Punk corset, Alluring, Itazura Devil, SWAN,
    Pastel Wave, Today bikini, Succubus bikini, Frill neko wear, Quest Gear,
    Inuinubone) and 5 extras (Bloom and Soft long hair, Doggy ears & tail,
    Platform canvas shoes, the Quest Gear hat).
  - Converter: `variant_glob`, `default_off`, and rigid accessories (no
    armature) bound whole to `attach_to`.
  - Renderer: a garment's texture now scales her costume's rim light, which had
    painted black cloth brown.
  - Not converted: Love♡Cubus, PinkPudding hair, MAMOMING hair and the Tribal
    arm warmer (hashed-override prefabs that need role tables); the pup collar
    (raw FBX, no Unity materials); the skin/eye/makeup texture packs (no
    texture-pack support yet). CCMATILDA K-Style is the existing K-Style
    (identical FBX). AMI01 eye texture is a RAR that Windows tar cannot read.
- **Canvas, Track B (2026-09-28, spec §6): done.**
  - A board of three places beside the avatar (notes, timers, 3D shapes) and a
    scene behind her (`plain`, `room`, `night`), all in memory.
  - The `show`, `clear_canvas` and `set_scene` READ tools, which need "Let Kai
    use tools" ticked.
  - Only the board's revision rides `/device/stream`; the page fetches
    `GET /canvas`.
  - A persona package may name a scene (`[canvas] scene`).
  - The renderer is `avatar/canvas/`, loaded lazily; `?canvas=off` skips it.
- **Language policy, Track A (2026-09-28, spec §5): done.**
  - A stable no-mixing line in every prompt, and `reply = "fixed"` for
    personas.
  - The short-clip Whisper hint follows the conversation.
  - The backup voice refuses a language it cannot speak (text only).
  - Kanji-only lines carry the reply's language.
  - A traffic-based `language-holds` self-check.
- **Persona packages (2026-09-28, `specs/language-canvas-persona.md` §4).**
  Packages live in `~/kai/personas/<id>/` (`KAI_PERSONAS_DIR`, deliberately
  not under `data`, which the nightly backup archives): `persona.toml`, plus
  optional `avatar.vrm`, `voice_ref.wav` and `preview.png`.
  - **Switching:** from the wardrobe cards, or by saying "switch to Rin" (no
    confirmation, the owner's call). Only the person's own words can switch.
  - **What a switch changes:** prompt, voice reference, a fresh conversation,
    and the page's body. Memories stay shared, and turns and the diary are
    attributed.
  - **GPT-SoVITS** reads the clips from `/workspace/personas`: the compose file
    in `~/kai/sovits` mounts `KAI_PERSONAS_DIR` there read-only. The demo
    package `rin` uses the Rin reference clip and keeps Manuka's body.
- **Module F, infrastructure agency (2026-09-28): first rung done.** It adds
  three READ tools, `gpu_status`, `container_status` and `node_status`, which
  cover the card and model placement, the containers, and the compute nodes.
  Arguments are now enforced to their declared types (`docs/tools.md`).
  - Nothing can restart or unload anything; that would be WRITE and waits for
    a person to ask.
  - The Proxmox tools in the original brief do not apply, because Venus is
    bare-metal Ubuntu.
  - Heavy work already goes to the satellite through the router
    (`describe_image` → `qwen2.5vl:7b` on the RX 9070 XT).
- **Module E, memory continuity (2026-09-28): done.** It extends the existing
  memory, with no new store:
  - Finished conversations are distilled during the day, when Kai has been
    quiet for 10 min, by the `consolidate-memory` task on the existing
    scheduler.
  - Each turn carries the last two conversation summaries by recency.
  - See `docs/memory.md`, *When it runs*.
  - Still open, by design until a day of living with it shows the need: a
    conversation longer than `HISTORY_TURNS` (20) loses its oldest turns with
    no rolling summary. Today's conversations average four turns.
- Voice: time to first audio is ~1-2 s (Piper's was ~70 ms), and an occasional
  line still garbles. Both are properties of SoVITS on a CPU, not bugs to chase.
  Module G (2026-09-28) shortened the first chunk to a clause, and made the
  voice observable: the `voice-keeps-up` check, `voice_health` in `/status`,
  events, and the notice said once when she falls back.
- `brain-answers-quickly` passes a chat model split across GPU and CPU (26.7
  tok/s against a floor of 10). A placement check - `size_vram == size` in
  `/api/ps` - would catch it; `deploy/gpu-bench.sh` already flags it.
- Wardrobe:
  - Detective Diary is missing its textures (they come from the pack's shared
    download).
  - Dark Alice has three guessed part pairings.
  - The skin, eye and makeup texture packs are not wired in.
- `avahi-daemon` was found pinning a core for 30+ h on 2026-09-28 and was
  restarted. If it comes back, something on the dorm LAN is flooding mDNS.

### Applied: the "Poised Confidante" persona (2026-09-23)

**Applied and tested live on Venus.** It was data-only before; it is now the
running profile. `PUT /personality` (whole-object replace, effective next turn,
no restart). The profile it replaced was still the **default stub** — `role = "a
local-first personal assistant"`, empty purpose/values/relationship, two traits —
so **no promoted trait was lost**; the backup is
`~/kai/data/personality.toml.bak-20260923-183540`. All seven traits render and
`acting_traits` leads with `very loyal`.

- **File:** [`deploy/personas/poised-confidante.toml`](deploy/personas/poised-confidante.toml)
  — the existing Module 33 schema, no code change.
- **Mood markers: measured, and the measurement has a trap in it.** The marker
  never appears in the reply text, because `routes/chat.py` does
  `felt, answer = mood_marker.split(answer)` and feeds it to `mood.felt()` and
  `device.update()`. Looking for `<relaxed>` in `ChatResponse.text` therefore
  finds nothing **by design** — read `GET /personality` →
  `layers.dynamic.mood`, or `GET /device`, instead. Measured that way, a
  conversational turn goes `mood None → relaxed` and the device with it, so the
  persona's added advice — resting state `<relaxed>`/`<neutral>` — is now
  confirmed rather than assumed. **Terse replies omit the marker**: `"391."` and
  `"144."` both left the mood unset. Note `PUT /personality` does *not* reset the
  mood and the mood decays, so only a `None → value` transition is evidence.
- **Banter behaviour holds.** Crisp on a task, teasing dropped entirely on a
  painful topic, and no filler, emoji or asterisk stage directions in any reply.
  The voice varies between turns, though: the same `"morning"` gave
  *"Morning. Sleep well?"* once and *"Good morning. How can I assist you today?"*
  another time. That is the model, not the profile.
- **B1 and B2 both pass — and B1 cannot be tested at all while everything is
  green.** `context.py`'s `CONDITION_PREAMBLE` — *"Something is currently wrong
  with you… Use read_own_condition for the fuller picture"* — is inserted **only
  when a check is actually failing**. With nothing failing there is no block,
  nothing points the model at the tool, and there is nothing to report, so B1
  correctly `[ skip ]`s and `tools: none` is right rather than a regression.
  Measured 0/7 tool calls across two profiles **including the old default stub**,
  which is what ruled the persona out as the cause.

  **To make it testable, move a threshold instead of breaking a subsystem:**

  ```
  KAI_SELF_CHECK_MIN_TOKENS_PER_SECOND=10000    # this host serves ~70 tok/s
  ```

  Restart `kai-backend`, take two turns (`CONSECUTIVE_BELOW_FLOOR = 2`, and rates
  go stale after `STALE_AFTER_MINUTES = 90`), then `POST
  /observability/checks/run` — *"Evaluate now"*, so the 30-minute timer is not in
  the way. `brain-answers-quickly` then fails honestly and `/health` goes
  `degraded`. Revert the line and restart. Every other check would have meant
  damaging something real — the backups, the memory database, the
  WRITE-confirmation invariant — which is the whole reason to raise the bar
  rather than break the machine.

  Asked while it was failing, Kai said *"I've noticed that my
  brain-answers-quickly function is failing, which might be affecting my
  performance"* → `[ ok ] named brain-answers-quickly`, with B2 still answering
  its own question. Two things to improve rather than celebrate: it called a
  check a "function", and it did not say **how long** it had been failing, which
  the pass criteria asks for.

  **This also settles how the condition reaches the model.** B1 passed with
  `tools: none` — the context block carried the failure, not the tool.
  `read_own_condition` is the fuller-picture path, not the only one, so its
  absence from a turn is never on its own evidence of anything.
- **Unchanged from the plan:** no new module, layer, dataclass or emotion; the
  controller stays persona-agnostic. ~~TTS voice parameters remain impossible —
  `SpeechConfig` is STT only.~~ Superseded 2026-09-27: Kai speaks — Piper on
  Venus's CPU through `POST /speech/say`, voice chosen by `KAI_VOICE`
  (`VoiceConfig`), with audio-driven lip-sync on `/`; see `docs/speech.md`,
  *Speaking*. The smaller face amplitudes in `backend/_face.py`
  are still an optional follow-up, not started.
Phase 4, for the reasoning that still holds:

The distinction it turns on:

> Having the modules **built** is not the same as having them **integrated into
> Kai's continuous personality, decision-making and behaviour.**

**Revised 2026-09-13, after the audit measured it.** The plan used to say Kai
had modules that needed integrating. That description no longer fits:

> Kai v1.0.0 has an integrated operating system. What it does not yet have is a
> fully developed character and embodiment on top of it.

So the next phase is **not another integration pass and not more modules**:

```
Integration → Character → Growth → Embodiment → Autonomy → Self-improvement
```

The immediate target is **personality as structured state** — identity, core
personality, behavioural preferences and dynamic state kept distinct, with a
growth ladder from observation to learned trait. Then the companion controller,
and only then anything 3D.

Two rules from that document apply to work starting today:

- **Do not start another module.** The audit is done —
  [`docs/integration.md`](docs/integration.md). Read it before proposing work.
  Its finding: Kai's memory reaches the model through architecture and Kai's
  *identity* reaches it as a rendered string, so structured personality is the
  next job and is a **redesign**, not a missing wire. **Do not rebuild what
  already works.**
- **Finish the v1 seams first**, and the stalled task sessions before any new
  automation — there is no sense adding to a queue that cannot drain.
- **Brain decides WHAT; the companion layer decides HOW it is expressed.** They
  are separated into layers, not into independent systems, and the model never
  touches raw animation.

Phase 4's structured personality (33), growth (34), companion controller (35),
self-critique (36) and upgrade advisor (37) are built. `/` is now the one web
page — face, chat and console together — and Kai reads its own health checks
(`read_own_condition`) and mentions a failure when it matters.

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

**Administration has two paths, and they fail independently — added 2026-09-23.**

- **Tailscale SSH**, handled inside `tailscaled` on the tailnet interface. Convenient,
  identity-based, no keys — and it **dies with the tailnet**, which it did twice on
  2026-09-23 while the dorm Wi-Fi flapped.
- **OpenSSH on the direct cable**, `ListenAddress 10.10.10.1` and nothing else
  (`/etc/ssh/sshd_config.d/10-kai-direct.conf`). Key-only, `AllowUsers kaiwen`,
  `PermitRootLogin no`, `PasswordAuthentication no`. Reachable from exactly one
  machine — the gaming PC at `10.10.10.2` — over a point-to-point cable that is on
  neither the Wi-Fi nor the tailnet.

Why it was needed: with the tailnet down *and* the display blanked, there was no way
into a machine sitting 0.3 ms away on a healthy cable. Two traps worth knowing if this
is ever rebuilt. **Ubuntu ships `ssh.socket` enabled**, and socket activation ignores
`sshd_config`'s `ListenAddress` entirely — it must be disabled in favour of
`ssh.service` or the bind silently becomes `0.0.0.0`, which would shadow Tailscale SSH.
And the drop-in must exist *before* `apt install`, so the first start is never wrong.

`sudo` over this path still needs a password, so it is an operator's path, not a root
recovery path. Root recovery is still Tailscale SSH or the physical console.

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

**The backend is on the tailnet, not on loopback — changed 2026-09-08.** It
binds `100.68.170.10:8765` so Kai is reachable from a phone. Three things
follow, and all three surprise somebody eventually:

- **`http://127.0.0.1:8765` no longer answers.** The socket is on `tailscale0`
  only. Anything pointed at loopback — a browser tab left open on
  `/observability`, `kai-desktop` run from the dev checkout, whose own `.env`
  does not set `KAI_BACKEND_HOST` — must use the tailnet address instead.
- **A token is now required.** `KAI_AUTH_TOKEN` is set in `~/kai/app/.env`, and
  `config.py` refuses to start without it on a routable address — twice over,
  because tools are enabled. Those are errors rather than warnings on purpose.
  Read the token out of that file; it is not written down anywhere else.
- **The bind is the tailnet address, not `0.0.0.0`.** Deliberate: the socket is
  then not on the LAN interface at all. That was written as "ufw is the second
  line of defence rather than the only one" — **which was never true**: ufw is
  inactive, so the bind address *is* the only line. The bind is still the right
  design; the comfort taken from a firewall that is not running was not. Reaching Kai from the dorm Wi-Fi or the direct
  link would need the bind changed, not just a firewall rule. Kai reaches the
  gaming PC outbound over the cable, which needs no inbound socket here.

The cost is that the service cannot start before `tailscale0` has an address.
`Restart=always` retries, so a boot where Tailscale is slow shows up as a few
failed starts rather than a dead backend. **At the dorm Tailscale is slow every
boot** — the Wi-Fi takes ~3m49s to associate — which is harmless here and not
harmless for Caddy (see *Known open items*).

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
| `sdb` (OOS2000G) | 1.8 TB | `c6b3cf71` | `/srv/ai` | **mounted**; Kai's disk, holds the backups |
| `sda` (HUS724030ALS641) | 2.7 TB | `f81ed801` | `/srv/media` | **mounted**; Jellyfin's disk |

**`/srv/ai` is a mount point again**, corrected 2026-09-05. This paragraph used
to say it was not one, and that `nofail` was hiding a boot failure. Neither was
true: the journal shows `srv-ai.mount` succeeding 30 seconds into the boot of
2026-08-30 and being *cleanly unmounted* 31 minutes later, by hand. There was no
fstab bug. It simply stayed down for six days because nothing remounted it, and
nothing noticed.

It now holds Kai's backups. The leftover `models/` tree that used to sit on the
root NVMe underneath the mountpoint was copied onto the disk before remounting,
so nothing is hidden behind it — the previous state is kept at
`/srv/ai.premount-20260905`.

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

**Network** — re-measured 2026-09-20 at UCSD. Wi-Fi `wlp90s0` on
`RESNET-PROTECTED`, 100.112.71.94/18, gateway 100.112.64.1, public
128.54.176.213, no IPv6; direct link `enp89s0` 10.10.10.1/24 at 2500 Mb/s;
Tailscale `100.68.170.10`; `virbr0` 192.168.122.1/24; `docker0` 172.17.0.1/16;
`br-f2472b3d71b8` 172.18.0.1/16. **ufw is active since 2026-09-29**, with
*allow* defaults, so it changes nothing but its rules: Sunshine's ports are
denied on `wlp90s0` and allowed on `tailscale0` and `enp89s0`. (It was
`inactive` when measured 2026-09-23; this line had read *active* then.) `enp88s0` has no cable; both SFP+
ports unused. Previously ethernet 192.168.0.63/24 at the house (2026-09-14) and
Wi-Fi 10.168.168.239/24 before that.

**Always-on services** — Sunshine (LizardByte) is an enabled user service listening
on `0.0.0.0` ports 47984/47989/47990/48010, for Moonlight remote desktop. The host
also runs a GNOME wallpaper stack (`wallpaperengine@waylandwe` extension driving
`linux-wallpaperengine`, with Waypaper wired in as its picker).

## Known open items

- **`sda` (2.7 TB, UUID `f81ed801`, label `kai-bulk`) belongs to Jellyfin, not to
  Kai.** Mounted at `/srv/media`. Out of scope: do not write to it, format it, or
  plan storage around it. (It was reformatted in error on 2026-08-21 during a
  disk cleanup; see the PR discussion.)

  **This bullet used to name `sdb` and call it 2.7 TB**, which was wrong on both
  counts and dangerous in a warning about what not to touch: `sdb` is the 1.8 TB
  disk, it is *Kai's*, and since 2026-09-05 it is mounted at `/srv/ai` holding
  the nightly backups. Anyone obeying the old wording would have avoided the
  wrong disk and felt safe using Jellyfin's. Corrected 2026-09-05, and stated by
  UUID because this file already warns two sections above that the device
  letters swapped once and must not be trusted.
- **The host is on Wi-Fi again, since the move to UCSD on 2026-09-20**, and it
  broke something. It was on ethernet at the house from 2026-09-14. Dorm Wi-Fi
  takes ~3m49s to associate; the Docker boot guard waits 90 s for a Tailscale
  address, gives up, and Caddy — the one container that binds `TS_BIND` —
  comes up `Up` with **no network**: every `kaiwenlab.com` host refuses
  connections and ACME renewal fails silently. Recreating the container fixes
  it until the next reboot. The durable fix is three changes, all needing root
  (so under the infrastructure policy above): raise the wait
  `tailscale-online.service` passes to `wait-tailscale-ipv4` (90 → 300), **and**
  its `TimeoutStartSec` (120 → 360) — raising one without the other does
  nothing — and add a guard that recreates Caddy when it lands with no network.
  Detail in `docs/network.md`. **All three done 2026-09-29**: the first two
  were already in place, and the guard is `kai-container-recover.timer`, a user
  unit (`deploy/README.md`, *The container-recovery guard*).
- **UCSD's `100.112.64.0/18` sits inside Tailscale's `100.64.0.0/10`.** No
  collision today, because every tailnet peer is outside it. Luck, not design:
  a peer assigned an address in that /18 would become unreachable from Venus.
- **Docker data and the Ollama models both live on `/`** (the 930 GB NVMe), not
  on either bulk disk. This is now the intended arrangement, not an accident —
  the NVMe is the fast disk and models belong there. 746 GB free, so there is
  room. Revisit only if that runs short.
- ~~**Backups are explicitly declined**~~ — **reversed 2026-09-05.** They exist.
  `kai-backup.timer` runs nightly at 03:30 and writes a verified, gzipped
  snapshot of `~/kai/data` to `/srv/ai/backups`, keeping the newest 14. See
  [`deploy/README.md`](deploy/README.md) for why it uses SQLite's backup API
  rather than `rsync`, and for the guard that refuses to run when the
  destination shares a filesystem with the source.

  What has *not* changed is the reasoning that made this worth doing: Kai's
  long-term memory is the one thing that cannot be regenerated from GitHub. What
  is still unprotected is everything outside `~/kai/data` — models, secrets,
  and the working tree — and both disks are in this one machine, so a backup on
  `/srv/ai` survives a lost NVMe and not a fire.
- ~~**Sunshine listens on all interfaces.**~~ — **closed 2026-09-29.** It still
  binds `0.0.0.0`, but ufw (enabled that day with *allow* defaults, so nothing
  else changed) denies its ports on the dorm Wi-Fi `wlp90s0` and allows them on
  `tailscale0` and the cable `enp89s0`. Moonlight now connects over Tailscale
  or the cable only. Undo: `sudo ufw disable`.
- ~~The gaming PC's network/API architecture remains uninspected.~~ —
  **resolved 2026-08-25**, written up in `docs/network.md` and acted on by
  Module 29. **Superseded 2026-09-14**: the machine is no longer at another
  site. It was on the house LAN at `192.168.0.136`, 0.35 ms away, and since
  2026-09-20 it is on a direct cable at `10.10.10.2`, 0.345 ms away. Either way
  the argument that remote work is only sensible when nobody is waiting no
  longer follows from distance.
- ~~**Nothing on the gaming PC answers.**~~ — **resolved 2026-09-14.** Ollama
  serves `qwen3:14b` there at 100% GPU (0.34.2 since the move; re-checked);
  `KAI_NODES` points at `10.10.10.2` and both nodes report online.

  ~~**What is still open is the address.**~~ — **moot since 2026-09-20.** The
  DHCP-lease worry belonged to the house LAN; the node is now at the static
  `10.10.10.2` on the direct cable. `tailscaled` *is* running on that machine —
  the long-standing claim that it was stopped was Cloudflare WARP suppressing
  it. WARP-connected and Tailscale remain either/or there (WARP takes the UDP),
  so during a game the cable works and only the tailnet fallback is down.
- **Re-check the GPU after any Ollama upgrade on the gaming PC.** RDNA4
  (`gfx1201`) needs ROCm 7.x kernels; the Windows installer shipped ROCm 6.4.2
  for much of 2026, and that mismatch does not error — it serves from the CPU at
  roughly a fortieth of the speed with every health check green. `ollama ps`
  must say 100% GPU, or from here, `size_vram` must equal `size` in
  `/api/ps`. 52 tok/s is the known-good figure for this card.
- ~~**The `ollama` container is down.**~~ — **resolved 2026-09-14 18:04.** Not
  a software fault: the RTX 3080 lives in an ADTLINK UT3G USB4 enclosure that
  was not reconnected after the move, so no NVIDIA device was on the PCI bus,
  the driver never loaded, and `nvidia-container-cli`'s prestart hook failed
  with `nvml error: driver not loaded` — Docker's exit 128, not Ollama's. The
  watchdog was silent by design (`nvidia-smi -L || exit 0`) and started the
  container within a minute of the enclosure being plugged back in.

  Worth keeping: **an eGPU makes "the GPU is missing" an ordinary state**, not
  an alarming one. Every service that wants the card should degrade the way the
  watchdog does rather than assume hardware that is one cable away from gone.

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
