# Phase 19 local handoff — Kai's room and operations book

Date: 2026-10-13. This records the local UI refinement on top of the Phase 18
deployment at `294d311`. At the time of this local review, no Phase 19 code
had been pushed or deployed, and no service, remote machine, model, disk, or
network setting had been changed. Later rollout evidence is separate from the
local layout and test evidence below.

## What changed

- `home_page.py` now treats the companion as a room: Kai and her avatar occupy
  the central stage, conversation opens explicitly, and touch controls are
  grouped as Conversation, A little affection, and Time together. A tap gets
  short visual feedback without adding a chat turn. The responsive chat header
  offers Close and a View shortcut; voice speed, layout, camera, device,
  follow-up, and status settings live in the separate room menu. Existing
  same-day/new-chat, voice, presence, privacy, and Deep Think paths remain.
- `console_page.py` keeps Overview, Systems, Activity, and Approvals. The new
  operations-book presentation shares palette, type, buttons, focus treatment,
  and status colors with the room. The header shows its render time, health
  summary, and pending-decision count. Machine and workload observations show
  their own age; a cached or unavailable workload cannot be displayed as idle.
  Console data still excludes chat transcripts and personal memory. Approval
  POSTs still require the bearer token.
- `ui_theme.py` holds the shared style tokens, light/dark palettes, focus and
  reduced-motion rules. The visual direction is parchment, forest green,
  brass, and layered panels rather than neon or a generic dashboard.

## Local evidence

The original and changed pages were rendered from FastAPI's `TestClient` into
local HTML and inspected in Edge headless. The final layout was inspected at
1280×800 landscape, 800×1280 portrait, and 500×844 narrow viewports, including
open chat, settings, and dark palette states. The 390-pixel Edge screenshot
was cropped by that browser's minimum viewport, so it is not counted as a
validated size. These static renders did not load the avatar asset or live
telemetry; they establish layout only. The physical ten-inch touchscreen,
touch reach, on-device contrast, frame rate, and real camera/voice behavior
remain to be checked on the deployed device.

Focused test result and lint result are recorded below.

## Deep Think, PC workload, and models

The Phase 18 code remains the optional user-invoked path: ordinary chat uses
Venus; Deep Think is disabled by default and requires a matching `vision-deep`
node, definite idle workload signal, and the existing GPU lease. Busy, stale,
unknown, unavailable, and failed PC paths fall back to Venus. This phase
changes presentation only; it does not enable the path or weaken the camera
gate. The last recorded workload result is historical Phase 18 evidence.
After the owner completed Tailscale identity verification, a read-only Venus
check on 2026-10-13 found the runtime checkout clean at `294d311`, with
`kai-backend.service` active. The backend's `/health` returned HTTP 200;
unauthenticated `/` and `/console` requests returned HTTP 401. These checks
confirm the prior Phase 18 runtime revision and basic backend reachability,
not a Phase 19 deployment or an authenticated UI/physical acceptance test.

Use the Phase 18 handoff's [read-only workload diagnosis and controlled model
comparison](phase-18-local-handoff.md) in a later authorized machine session.
Do not infer GPU placement, backup condition, or vision availability from
these renders. The Qwen3:14B 16K/32K figures in the roadmap are historical.

## Later live acceptance

Review this diff and exact runtime `.env` first. For deployment, use the
documented Linux deployment gate
`KAI_TEST_SCOPE=phase18 KAI_SKIP_WARMUP=1 ~/kai/deploy.sh`; keep Deep Think off
until the workload signal and GPU sharing are verified on both machines.
Check the real backup mount, then render and interact with `/` and `/console`
on the actual display in portrait and landscape. Exercise conversation,
touch, quiet mode, settings, follow-ups, stale/offline telemetry, and token-only
approval. For a deliberate Deep Think test, compare idle, busy, unknown, and
offline PC states, and verify that vision and reasoning do not overlap.

## Final verification

`pytest -q tests/test_phase19_ui.py tests/test_phase18.py tests/test_phase17.py
tests/test_backend_home.py tests/test_backend_console.py`: **62 passed**, one
existing Starlette/httpx deprecation warning. A final Phase 19-only rerun
after the last style adjustment: **3 passed**, same warning. Ruff F/I/B/UP/SIM
on the changed Python files, Python compileall, and `git diff --check` passed.
No unrelated test failure occurred in these focused runs. The repository-wide
suite and mypy were not rerun for this presentation-only slice.

## Header overlap follow-up

After the first Phase 19 rollout, the owner found System status, Wardrobe, and
Settings overlapping. The wardrobe HUD still used its old top-right position
inside the stage. The follow-up gives it a dedicated slot between the other
two header controls; its expanded panel opens below that row. Local mock-HUD
renders at 1280×800, 800×1280, and 500×844 show separate controls, including
the expanded wardrobe at 500×844. The real avatar and physical touch display
still need owner acceptance. The regression test checks the docking contract.
The local Phase 19/home/avatar/Phase 17 focused set passed **43 tests** with
one existing Starlette/httpx deprecation warning; Ruff, Node syntax checking,
and `git diff --check` passed.
