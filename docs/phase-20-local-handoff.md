# Phase 20 — Companion presence (local handoff)

2026-10-13. Local, uncommitted implementation based on main `3d32aad`.
No push, deployment, service restart, networking change, or model load/unload.
Phase 16 remains complete; bounded routines move to Phase 21.

## Changes and configuration

- Home now defaults to full-body framing while respecting saved framing and the
  query override. The scene occupies most of the page; chat opens on request.
  System status, Wardrobe, and Settings retain separate header slots.
- Existing Room scene adds a floor, rug, furniture, books, lamp, curtains, and
  plant using procedural project geometry. Select Room via Wardrobe → Scene.
  Existing scene choices remain intact. Ambient motion is small; reduced-motion
  preference freezes it, reduces breathing/pet motion, and removes heart particles.
  No extra shadow lights or external assets were added.
- Settings → Awareness & privacy controls date/time, IANA timezone, and optional
  connection status. Clock defaults on; connection defaults off. Preferences
  stay in browser localStorage. Clock uses the browser clock (not a server time
  assertion). Invalid zones retain the previous working setting. Connection
  evidence expires after 30 seconds; unknown, stale, unavailable, and connected
  remain distinct. This signal describes the feed, not whole-system health.
- Gesture replacement/cancellation blends from the rendered pose over 350 ms.
  Queued gestures are cleared on interruption; held objects remain held while
  arms settle. Cup tilt eases back. Walk translation and gait share eased speed.
  Missing/empty/invalid-duration clips retain procedural fallback. Idle clip
  tracks remain untouched when the gesture layer does not own the bone.
- Voice cancellation also cancels motion. Existing audio queue/barge-in behavior,
  same-day history, new-chat, approval boundary, and routing are retained.

## Evidence

Read-only Venus inspection during this task found clean runtime revision
`3d32aad` and active backend service. This establishes the previous deployment,
not a deployment of these changes. Existing Manuka VRM inventory: VRM 0.0,
51 humanoid bones, no embedded animations; clips/index.json was empty. The
existing 165,135,100-byte avatar was copied to a temporary local preview only.
No character asset is included in this diff.

Browser preview used the real existing avatar with a local static Room fixture;
API requests were unavailable, so it does not demonstrate live chat or telemetry.
Checked 1280×800 landscape, 800×1280 portrait, and 390×844 narrow viewports.
Landscape scene measured 580 CSS px high (~73% of viewport); portrait ~1000
(~78%). Header controls were separate, chat/settings opened and closed, clock
visibility toggled, and a local Hug action produced feedback. Narrow layouts
scroll to reach all controls. Actual monitor resolution/zoom remains unknown.
Screenshots: `outputs/phase20/landscape.jpg` (local preview).

Focused command:

```powershell
.venv\Scripts\python.exe -m pytest -q tests/test_phase20_presence.py tests/test_gesture_poses.py tests/test_phase19_ui.py tests/test_phase18.py tests/test_phase17.py tests/test_backend_home.py tests/test_backend_avatar.py tests/test_canvas.py tests/test_home_voice_queue.py tests/test_hand_gestures.py
```

Result: **116 passed**, one existing Starlette/httpx deprecation warning.
After the final clip-ownership fix, Phase20 + voice queue + home history rerun:
**11 passed**, same warning. The first broad run had 115 passed/1 failed because
its voice mock lacked dispatchEvent; it now verifies the motion-cancel events.
Ruff F/I/B/UP/SIM on changed Python files passed. Node syntax and diff checks
passed. No full-suite claim is made.

Repository mypy: **7 errors in 4 unchanged files** (176 files checked):
`tools/builtin/system.py:25` Windows getloadavg; `speech/voice.py:321,356,377`
connection typing/unreachable code; `memory/__init__.py:661` sorted key;
`backend/routes/device.py:400,403` dict unpacking. Separate from focused tests.

## Remaining acceptance and safe next steps

Review the local diff before a separately requested deployment. Physical touch,
frame time/iGPU performance, seated poses, feet contact, cup-to-mouth alignment,
feed/hug clipping, gesture cancellation while holding props, and subjective
motion quality remain unverified. Numeric pose tests and screenshots cannot
certify realistic movement. No personal voice recordings were created.

On the actual display, record viewport and zoom, try portrait/landscape, open
chat/settings/wardrobe, test pet/feed/hug/drink, walk/sit/stand, interrupt during
speech and object actions, then confirm the next turn recovers. Repeat with
reduced motion. Record frame-time samples before increasing scene complexity.

Deep Think stays explicit, disabled by default, and fail-closed for busy,
unknown, stale, or offline PC evidence. Ordinary chat stays on Venus. Existing
vision/reasoning mutual exclusion, minimal context, token-only approvals, and
console privacy are unchanged. Use the Phase18 handoff for private workload
endpoint diagnosis and a controlled candidate-model benchmark; this task did
not modify firewall/network settings or test live GPU residency/performance.
The Qwen3:14B 65.7 tok/s at 16K and poor 32K measurements remain historical.

Live backup mount/backup/isolated restore/SQLite integrity and GPU acceptance
remain open. Never create a substitute backup directory on the system disk.
The successful read-only admin check here does not establish long-term SSH
reliability. For later authorized deployment, review exact environment and use
the documented deployment pipeline; do not infer approval from this handoff.
