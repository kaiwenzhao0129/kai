# Phase 17 local handoff — Useful ambient vision and companion controls

Local code only, 2026-10-12. Phase 16 remains complete. No Venus or Gaming PC
commands, deployment, service restart, disk mount, model change, or live hardware
validation were performed for this slice.

## What changed

- The home screen opens with Kai and her 3D space as the focus. Talk opens a
  conversation panel; Settings opens a separate touchscreen panel. The current
  portrait and landscape layouts remain responsive. Pet, Feed, Hug, Listen,
  Join me, Stop/Resume activity, and Quiet mode are visible touch controls.
  Pet/Feed/Hug use the existing body motion layer without creating a chat turn.
  The small idle sit/stand rhythm is client-side presentation only, while the
  existing avatar continues its breathing, gaze, and expression motion.
- Follow-ups still use Phase 16's task clock, reason, quiet hours, opt-in,
  frequency gate, and atomic offer state. A migrated `initiative` setting is
  `quiet`, `visual` (default), or `spoken`. `quiet` suppresses offers; `spoken`
  only attempts an automatic opener after browser audio was unlocked, presence
  is indicated, and Gaming PC telemetry is definitely idle. An accepted
  **Do it together** choice is stored and uses the same continuation
  conversation as Talk now, while starting the local shared resting activity.
  A definite busy workload suppresses offers; if a workload endpoint is
  configured but its status is unknown, offers also wait. An unknown workload
  never authorizes camera capture or automatic speech. Snooze, dismiss, disable,
  refresh, and reconnect retain the existing durable state.
- Speaking rate is per-browser `kai.voice-rate` in localStorage: 0.85×, 1×,
  1.25×, or 1.5×. It sets Web Audio source playback rate for every generated
  segment, including fallback notices, without changing synthesis or the
  barge-in cancellation path. Quiet mode is also per-browser and suppresses
  output speech and visible follow-up offers until resumed.
- Optional live camera status names disabled, user-paused, busy, unavailable,
  unknown, stale, and ready. It exposes an active indicator and last-observation
  time. A pause/disable racing a capture drops that frame; a late result cannot
  republish after the stop. The last text description stays in process memory
  only; repeated identical descriptions increment a counter without making a
  new description. No frames or camera-derived profile are persisted. The
  presence hint recognizes only a few explicit English descriptions of a
  visible person or no person, with modest confidence; all other cases say
  **I'm not sure**. The user can correct presence for 30 minutes in
  sessionStorage. Studying is a user-selected activity, never inferred from
  image content. The current browser sends these short-lived, source-labeled
  hints with a chat turn, so Kai can answer a status question while calling
  uncertainty out; they do not become memory or a permanent profile.
- Signed-in browsers on the same Kai backend claim one server-owned daily
  conversation pointer in the existing SQLite memory database. Explicit New
  chat replaces that pointer while retaining older conversations. Turns can
  carry a user-selected Venus/Gaming PC device label, which Kai receives as an
  unverified contextual label and the history API returns. The UI shows sync
  state, polls for another device's change, and keeps an unsent draft across
  refresh in sessionStorage if the server is offline or another device changes
  chats. A **Use current chat for draft** control resolves a cross-device
  change explicitly. It never auto-replays a
  failed send. A delivery-uncertain draft checks server history before a
  manual resend, to avoid a duplicate after a lost response. The selected
  device name is attribution, not proof of hardware or model placement.

## Configuration and controls

The monitor still defaults to the existing `KAI_CAMERA_LIVE_ENABLED` policy;
the new screen can turn this process's live monitor on, pause it, or turn it
off. The boolean choice persists in
`KAI_DATA_DIR/camera-monitor-control.json` so a
manual pause or disable survives a service restart; an unreadable control file
fails closed to disabled. The file contains no image or description. Captures remain
gated by `KAI_CAMERA_WORKLOAD_URL`, the configured vision model, and the
vision-only Gaming PC node. `GET /vision/workload` can report busy or idle
without enabling the camera. A missing or ambiguous workload signal fails
closed for capture. The signed-in cookie can reach only these specific camera
presentation controls; write-tool approvals and memory mutations still
require the bearer token.

In Settings, enable follow-ups deliberately, choose initiative, set quiet
hours and the minimum interval, or review/clear individual follow-ups. Select
the browser's device label before sending turns. The SQLite pointer and turn
labels stay in the same local `memory.db`; no cloud sync or separate store was
added. The server's local calendar day defines the shared chat day. Offline
devices cannot send new turns; their typed draft stays in the browser until
connectivity returns. No background queue or silent replay exists.

The layout takes inspiration from CODE27's [published support guide](https://code27.com/pages/companion-hub-product-support):
distinct talk, character-interaction, space, and settings controls. Kai's
graphics, data boundaries, and interaction behavior remain her own.

## Evidence and open acceptance

The final focused selection passed **71 tests** with one Starlette TestClient
deprecation warning. Python and Node tests cover daily pointer/new chat,
concurrent claims, persisted device
attribution, old follow-up-setting migration, initiative and acceptance,
camera stale/disabled/race behavior, workload uncertainty, home-script syntax,
touch control reachability, speaking rate, and voice interruption. See the
test command below. A wider local regression run reached **202 passed and 2
failed**. Both failing assertions are in `tests/test_conversation_memory.py`:
they expect an irrelevant stored fact to be recalled for the prompt `hi`. The
relevance/recall implementation was unchanged in this phase; this handoff does
not count those failures as passes. Ruff's non-line-length checks passed on
the modified logic and test files; `backend/app.py` retains an older
import-order warning. Mypy still reports seven unrelated Windows/stub and prior
typing issues in `tools/builtin/system.py`, `speech/voice.py`,
`memory/__init__.py`, and `backend/routes/device.py`; none points at the new
Phase 17 code. These are mocked local tests, not physical calibration or live
measurements.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_phase17.py tests/test_phase16.py tests/test_home_history.py tests/test_home_voice_queue.py tests/test_home_splitter.py tests/test_backend_vision.py tests/test_camera_validator.py tests/test_auth.py
```

Before live acceptance, review the complete diff and the actual Venus runtime
configuration; deploy only in a separately authorized machine session. On the
real rig, check camera-on/paused/busy/unavailable states, last observation and
repeat count, no frame files, description latency and quality, Gaming PC
vision-only model residency, Venus chat continuity, portrait/landscape touch
reach, avatar contact/pose/frame time, four voice rates and barge-in, and two
browser devices exchanging turns/New chat through one backend. Confirm the
Gaming PC workload endpoint reports definite activity before relying on it.
Presence recognition from free-form vision text is only a cautious hint; it
cannot certify identity or studying. The companion idle gestures and layout
have not been judged on the actual display. No current GPU speed, backup,
restore, remote connectivity, or live camera result is claimed here.
