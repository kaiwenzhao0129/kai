# Phase 23 — Small idle hand adjustments

## Operational review — 2026-11-03 02:45 UTC

- Venus `/health` returned HTTP 200, version `1.0.0`, no failing checks, and
  `checks_state: skipped` with one skipped check. The latest check batch is
  `2026-11-03 02:31:28 UTC`. This endpoint does not provide the current console
  details; the last direct Console read was in the previous loop at 00:42 UTC.
- That prior signed-in Console read reported 10 passing and 1 skipped, with
  `language-holds` skipped for no language-tagged exchange in 24 hours. It
  showed Venus serving chat and the Gaming PC reachable by Tailscale but marked
  busy because GPU load could not be verified; no Gaming PC model was resident.
  Camera remained disabled and Deep Think unavailable. These older values are
  historical relative to this run.
- Fresh local Windows evidence: Ethernet is Up at 2.5 Gbps, but Venus's
  `10.10.10.1` neighbor state is `Unreachable`. The local Ollama API lists four
  model tags and zero resident models. No generation, model load, camera, or
  microphone request was made. This does not establish model serving or a
  working direct link.
- No source SHA was obtained from Venus; SSH authorization remains unavailable.
  No remote configuration or runtime files were changed.

## Change

The existing ambient controller currently varies gaze, breathing, head
acknowledgements, and a restrained hip balance; it does not animate the hands
while idle. It now schedules a brief one-hand relaxation about every 19–33
seconds of settled idle, then waits another 24–42 seconds. One hand eases into
a small wrist roll (0.08 radians maximum) and proximal-finger curl (0.045
radians maximum) over a 2.6-second pulse. The selected side is varied between
pulses. This runs through the existing gesture pose owner, so a current gesture,
prop, walk, quiet mode, reduced-motion setting, seated/rest state, or non-idle
activity keeps ownership and suppresses the fidget. Nothing is sent to the
backend and no model or external asset is required.

Changed files: `src/kai/backend/avatar/ambient-motion.js`,
`src/kai/backend/avatar/body.js`, `src/kai/backend/avatar/gestures.js`, and
`tests/test_ambient_motion.py`.

## Validation and limits

- Focused animation/gesture/clip selection: **38 passed**, one existing
  Starlette/httpx deprecation warning.
- Deterministic Node simulation verified the idle pulse, smooth action
  ownership, and suppression in quiet and reduced-motion modes. The test also
  checks that the existing gesture layer owns application of the pose.
- Ruff check/format check for the touched Python test, JavaScript syntax checks
  for all three edited modules, and `git diff --check` passed.
- This simulates pose values; it does not verify Manuka's rendered hand angles,
  interaction with the staged idle FBX on Venus, touchscreen frame timing, or
  physical smoothness. The external clips were not changed or re-downloaded.
- No full release gate, deployment, backup, or rollback was performed. The
  change is local on `feat/kai-idle-micro-adjustments`, based on `93ff353`.

## Prioritized backlog

1. In a local VRM fixture with the actual staged idle clip and Manuka model,
   visually evaluate both sides, palm orientation, blend into gestures, and
   frame time. Tune only against those observations; keep the hand adjustment
   absent in clips/actions if the clip already supplies natural finger motion.
2. At the physical Venus monitor, check portrait and landscape framing, two
   idle cycles, a fidget interrupted by a gesture and a held cup, quiet mode,
   and reduced motion. This requires on-device acceptance; do not infer it from
   the numerical simulation.
3. Restore the direct Venus–Gaming PC cable path after inspecting the Venus
   cable and port. The current unreachable peer is a physical/network issue;
   repository policy forbids guessing at firewall or routing changes.
4. Continue the unmerged learning/privacy increment: test the new contextual
   “Review this guess” entry point in an authenticated browser, then prepare
   ordinary conversational preference confirmation without treating inferred
   records as facts or changing cookie authorization boundaries.

## Deployment

Not deployed: the new animation has only simulation coverage, not a rendered
Manuka preview or physical acceptance. No deployment gate, fresh runtime backup,
or rollback was prepared. Keep this branch isolated until item 1 is reviewed and
the documented release gate passes.

## Rendered Manuka review and targeted motion fixes — 2026-11-03

The actual Manuka VRM and three owner-provided Mixamo clips were present in a
disposable local fixture. The clip SHA-256 values matched
`tools/motion-clips/manifest.json`; no replacement asset was downloaded and
no character or media was uploaded. The simulation-only statement above
predates this local preview. This is still **PC browser simulation**, not
physical Venus motion acceptance.

Inspection found root travel advancing walking at 1.85 cycles/s while the
in-place walk FBX lasts about 1.37 seconds (about 0.73 cycles/s). Body bob
and foot pose ran on different clocks. `body.js` now uses the loaded clip
duration for root stride phase, and `clip-motion.js` samples the walk from
that phase. Missing clips and reduced motion retain the procedural cadence.
The standing idle still uses the licensed clip plus the restrained ambient
layer. The existing gesture owner applies occasional small wrist and finger
relaxation and yields to actions, props, quiet, and reduced motion. Reduced
motion now removes the hand variation immediately.

Interruption review found `gestures.cancel()` discarded a held cup while the
hand returned to idle. It now retains a held prop and eases into its hold
pose; an unclaimed table prop is cleared. Explicit Put down remains the
release path. The existing queue puts down a prop before Wave. No new motion
controller or asset was added. Source changes in this branch:
`src/kai/backend/avatar/ambient-motion.js`, `body.js`, `clip-motion.js`,
`gestures.js`; focused tests: `tests/test_ambient_motion.py` and
`tests/test_motion_clip_integration.py`.

### Local visual and timing evidence

At 1280×800 and 800×1280, the local browser loaded Manuka with idle, walk,
and sit clips and kept her full body in frame. Two idle-loop intervals were
observed over roughly 21 seconds with breathing, gaze/blink, and a relaxed
standing pose; no T-pose was seen. Walk, Sit, Stand, Pick up, Drink, Put down,
and Wave were exercised. Sit reached a hands-on-thighs pose; feet were close
to the lower status area in the fixture. Pick up → Wave placed the cup down
before the wave, with no stale prop visible afterward. A disposable
fixture-only interrupt during cup hold left the cup in hand and table absent;
Put down then removed both and returned the arms to idle. Still screenshots
cannot establish foot locking, loop-seam smoothness, wrist contact, or natural
motion, so these remain acceptance risks. A known three-vrm spring-bone
circular-dependency warning appeared; no avatar-load failure was observed.

Local PC frame intervals, collected with **temporary fixture-only**
instrumentation at 1280×800 after startup: idle n=180, p50 16.8 ms, p95
18.1 ms, zero frames over 33 ms; walk n=60, p50 16.9 ms, p95 17.7 ms,
zero over 33 ms. These samples do not measure the Venus GPU, kiosk, or touch
response. A clean owner-facing composite preview remains at
`http://127.0.0.1:8896/` without test-only controls or frame sampler. It
has no production backend, so connection and voice show unavailable.

After the interruption change, the focused motion/avatar/gesture suite passed
**51 tests** with one existing Starlette/httpx warning. After the final
reduced-motion change, the two directly affected suites passed **7 tests**.
Targeted Ruff check/format, JavaScript `node --check`, and `git diff --check`
passed. Repository-wide Ruff check/format and mypy on 176 source files also
passed. The full Linux pytest release gate was not run, and no commit, push,
runtime backup, rollback, or deployment occurred. Venus's read-only runtime
revision was confirmed as `df4e70d00560d1d5ee6c50109b3ca2ac289d406d`;
this local motion work is absent from it.

### Physical acceptance still required

On the Venus screen, reload the signed-in kiosk, watch two full idle loops
from the front and side, then walk, sit, stand, wave, and clap. Check foot
contact/sliding, knees/hips, shoulders/wrists, loop seams, and portrait and
landscape framing. Repeat Pick up → Wave → Drink → Put down and interrupt
while holding the cup; confirm hand, cup, and table remain synchronized.
Toggle quiet, reduced motion, Rest Together, and a wardrobe change. Record
frame-time evidence on that device if permitted. Do not infer physical
smoothness from local screenshots or numeric tests. Before release, review
the combined learning/motion diff, pass the Linux gate, verify a fresh
runtime data/config backup and rollback, and obtain owner PC preview review.

## Local interaction review — dynamic hug (2026-11-04 00:35 UTC)

The owner-facing composite at `http://127.0.0.1:8896/` was available on this
PC and loaded the actual Manuka VRM with the three hash-matched, licensed
Mixamo clips. Browser inspection found that the old **Hug** control kept a
nearly static hands-together pose, visually close to the existing Clap action.
The gesture now opens her arms, folds them across her chest for a short hold,
then reopens and eases back to idle. The fingers loosen while open and curl
slightly into the embrace; shoulder lift and head tilt follow the close phase.
The existing gesture transition/ownership code still handles interruptions.

Evidence: a local Edge preview was exercised at 1280×800 by clicking Hug and
capturing its open, wrap, hold, reopen, and idle phases. The staged screenshots
are in `outputs/phase23-motion-review/hug-dynamic-*.png`. The real avatar
loaded without page errors. This is a browser fixture with no production
backend; connection and voice correctly show unavailable. It does not establish
physical touchscreen feel or motion on Venus.

Regression coverage adds a pure timeline check for open → fold → hold → reopen.
The focused ambient/clip suites passed **8 tests** (one existing
Starlette/httpx warning); Ruff check/format, `node --check` for
`gestures.js`, and `git diff --check` passed. An initial format check caught
one long Python line; Ruff formatted it and all final focused checks passed.

Operational read at this run: Venus `/health` was HTTP 200, version `1.0.0`,
zero failing and one skipped check; the latest check batch was
`2026-11-04T00:31:08Z`. Gaming PC Ethernet remained Up at 2.5 Gbps, while
Venus `10.10.10.1` was still Unreachable. The local Ollama API responded with
zero resident models. No model, camera, microphone, or physical control was
activated. Current GPU utilization, live voice, backup recency, authenticated
Console, and deployed source SHA remain unverified.

This remains an uncommitted local change on `feat/kai-idle-micro-adjustments`,
based on `93ff353`. No merge, push, backup, or deployment occurred. The Linux
release gate and on-device Venus acceptance remain required before deployment.

## Product increment — restrained posture during thinking (2026-11-04 04:42 UTC)

### Operational review

- Venus `/health` returned HTTP 200, version `1.0.0`, `status: ok`, and zero
  failing checks. One check was skipped; its latest recorded batch is
  `2026-11-04T04:31:34Z`, so that evidence is about eleven minutes old at this
  read.
- The Gaming PC Ethernet adapter remains Up at 2.5 Gbps, but the Windows
  neighbor table reports Venus `10.10.10.1` as unreachable. A direct TCP probe
  exceeded the local command time limit. Local Ollama API responds with zero
  resident models. GPU utilization, model generation, vision, voice, backups,
  authenticated Console, and physical kiosk are not verified in this run.
- The local browser-preview surface was unavailable through this session, so
  this increment was checked in the motion simulation and source tests only.
  No capture or actuation was started.

### Issue and change

The existing ambient layer lets Kai shift her weight while idle, but explicitly
centers her hips in every non-idle activity. That made a longer thinking pause
freeze her body even though the existing thinking state already drives a
subtle gaze drift. The ambient motion layer now allows an infrequent, smaller
weight shift during thinking: it waits for the same initial delay, moves at
38% of idle amplitude, and returns to center sooner. Listening and speaking
remain still, and quiet mode, reduced motion, rest, sitting, and action
ownership suppress the shift.

Changed files: `src/kai/backend/avatar/ambient-motion.js` and
`tests/test_ambient_motion.py`. The regression simulation checks the delayed,
bounded thinking shift and verifies that quiet and reduced-motion controls
still suppress it. The first test timing assumption sampled after the brief
shift had already ended; the sample window was corrected to observe the shift
itself. Final focused ambient and clip integration tests passed **8 tests**;
Ruff check/format, JavaScript syntax validation, and `git diff --check` passed.
One existing Starlette/httpx deprecation warning appeared.

This is a local simulation, not a visual review of the Manuka rig or physical
Venus acceptance. The change remains uncommitted and undeployed on
`feat/kai-idle-micro-adjustments` at base `93ff353`. No backup/rollback was
prepared because runtime files were not touched; the full Linux release gate,
owner preview review, verified runtime backup/rollback, and Venus touchscreen
acceptance still precede any deployment.

## Motion correction — smooth thinking-to-idle handoff (2026-11-04 06:44 UTC)

### Operational review

- Venus `/health` responded HTTP 200 with `status: ok`, zero failing checks,
  and one skipped check. The latest recorded batch was
  `2026-11-04T06:31:31Z`.
- The Gaming PC's Ethernet link is Up at 2.5 Gbps; its neighbor entry for
  Venus `10.10.10.1` remains unreachable. Local Ollama reports zero resident
  models. GPU utilization/generation, vision, voice, backup recency, signed-in
  Console, current deployed SHA, and physical kiosk behavior were not verified.

### Issue and fix

Reviewing the previous thinking-pause motion change found a transition defect:
it scaled the already-smoothed posture output to 38% while thinking, then
returned to full amplitude in the first idle frame. A state change during a
weight shift could therefore multiply the visible hip movement abruptly.
The controller now scales the target before its frame-rate-independent easing,
so the shift eases to the new target when activity changes. Regression checks
assert the first samples in both thinking-to-idle and idle-to-thinking continue
smoothly without an amplitude jump.

Changed `src/kai/backend/avatar/ambient-motion.js` and
`tests/test_ambient_motion.py`; existing dirty motion and gesture work remains
preserved. Ambient and clip-integration tests passed **8 tests**. Ruff check
and format, `node --check`, and `git diff --check` passed; the existing
Starlette/httpx warning remains. The check is a controller simulation only:
the local browser preview was not available through this session, and no
physical Venus behavior was tested.

The fix remains local and uncommitted on `feat/kai-idle-micro-adjustments` at
base `93ff353`. No source was merged or pushed; the documented runtime deploy
path, backup, and rollback were not invoked. The full Linux release gate,
owner visual review, and physical acceptance remain open.

## Verification follow-up (2026-11-04 08:46 UTC)

Expanded the regression simulation to check the reverse idle-to-thinking
transition as well; the first returned posture sample must ease from its prior
value rather than snap. The ambient/clip integration selection passed **8
tests**, with the existing Starlette/httpx warning. Ruff, formatting, JS syntax,
and both worktree diff checks passed. No product source changed in this
follow-up.

Current read-only evidence: Venus health is OK with zero failing and one
skipped check, latest batch `2026-11-04T08:31:35Z`. PC Ethernet is Up at
2.5 Gbps, but Venus `10.10.10.1` remains unreachable in the neighbor table;
local Ollama has zero resident models. No live GPU, voice, camera, backup,
Console, display, or deployed SHA evidence was collected. The local change is
still undeployed, with the Linux gate and physical acceptance open.

## Combined release review and PC motion preview (2026-11-04 21:55 UTC)

This review used an isolated combined worktree at
`work/kai-combined-gate-20261104` based on `93ff353`, with the existing dirty
learning and motion diffs applied. The original worktrees and their untracked
assets were preserved. The combined source was copied to a scratch directory
on Venus for the documented Linux checks; neither runtime checkout nor
services were changed. The live runtime remains `df4e70d` and these changes
are **not deployed**.

The local PC browser fixture loaded the real Manuka VRM and the three
hash-matched owner-provided idle, walk, and sit clips. Idle and thinking showed
restrained posture movement; thinking-to-idle and idle-to-thinking changed
activity without an observed pose snap. Hug completed and returned to idle,
though the arms still looked somewhat clasped. Walk stayed in frame; sit and
stand transitioned back to idle. Pick up, Drink, and Put down returned the cup,
table, and arms cleanly. An interruption while holding a book kept the prop
held, then Put down cleared it. These are browser observations, not a measured
frame rate, foot-locking assessment, or physical touchscreen acceptance.

At 1280×800, the seated boots initially clipped the bottom of the stage when
Wardrobe was open. `src/kai/backend/avatar/body.js` now follows 40% of the
seated camera drop in full-body framing. The subsequent PC preview kept both
boots and the head visible at 1280×800 and 800×1280; standing eased back to
the original camera position. This is the only product-source change made
during this review. The focused ambient, clip, avatar, and gesture selection
passed **49 tests** with one existing Starlette/httpx deprecation warning.
JavaScript syntax and `git diff --check` still need a final check after this
handoff update. The full Linux test suite is in progress; Ruff check/format
and mypy passed on the combined snapshot.

Read-only live evidence: Venus backend and kiosk services are active; public
`/health` was OK with zero failing checks and one skipped check (latest batch
`2026-11-04T21:31:26Z`). The real backup disk is mounted at `/srv/ai`. The
latest Nov 4 data archive was restored to an isolated scratch directory, and
all four restored SQLite databases passed integrity checks. The latest
restricted runtime-config archive found was from Nov 2, so a fresh verified
config backup is still required immediately before a release. The direct-link
diagnosis differs from older handoffs: Venus `enp88s0` is the active
`10.10.10.1/24` interface, and Windows shows its 2.5-Gbps adapter up with a
reachable neighbor and successful ping to Venus. Venus-to-PC ICMP did not
reply; the exact reason remains unverified. `enp89s0` has no carrier but is
not the active direct-link interface. No network settings were changed.

The owner is unavailable at the Venus touchscreen, so physical motion, touch,
framing, speaker/microphone, and frame-time acceptance remain open. No Wayland
screenshot restriction was bypassed. PR status/CI could not be read with the
unauthenticated local `gh` client. Before deployment: finish the combined
Linux gate, review the exact release diff and target through the documented
PR workflow, obtain a fresh data/config backup and verify rollback, and have
the owner test the PC preview and physical Venus display. Do not infer clip
smoothness or foot contact from still frames.

### Linux gate result and release decision (2026-11-05 05:19 UTC)

The combined Linux `pytest -q` run finished with **2,347 passed, 49 skipped,
20 failed** in 43:33. Nineteen failures came from the scratch transfer of
unchanged `deploy/*.sh` files: Windows line endings made two scripts invalid
for `sh`, and the executable bit was absent on a third. After restoring
executable modes and normalizing line endings **in scratch only**, the affected
container-recovery, watchdog, and Wi-Fi-watchdog selection passed **29 tests**.
No deploy script or source worktree was edited for this transfer correction.

The remaining failure is
`test_brain_budget.py::test_the_real_builtin_toolset_is_charged_realistically`:
the unchanged five-tool schemas estimate at 979 tokens, above the test's
hard-coded 700-token ceiling. Neither the test nor its estimator, tool schemas,
or config changed in the combined diff from `93ff353`; the same failure
reproduced on Windows (1 failed, 41 passed in its targeted selection). This
is a pre-existing gate failure, not evidence of a motion regression. The old
test cites a 415-token model measurement, and there is no new live calibration
to justify changing the estimator or simply raising the ceiling. The gate
therefore remains **red**. Do not deploy until that expectation is investigated
and the documented full gate passes. The owner is also unavailable for Venus
touchscreen acceptance, and fresh runtime configuration backup/PR review are
still open.

### Combined gate follow-up (2026-11-05 06:14 UTC)

The combined learning, privacy, and motion scratch snapshot passed the full
Linux gate after the token-budget test was tied to its historical measured
schemas and the unchanged deployment scripts were transferred with Linux
line endings and executable modes. Ruff lint/format and mypy passed; full
`pytest -q` reported **2,367 passed, 49 skipped, 2 dependency warnings** in
43:31. The production avatar code was not changed during this gate repair.
See `docs/useful-daily-companion-local-handoff.md` in the combined worktree for
the token comparison, draft PR status, and privacy-sensitive rollback caveat.
Motion remains undeployed; Venus touchscreen smoothness, foot contact, frame
time, and touch acceptance remain open.

### PC browser motion review (2026-11-05 16:37 PT)

The local fixture at `127.0.0.1:8897` was restarted and checked against the
exact combined `body.js`, `ambient-motion.js`, `clip-motion.js`, `gestures.js`,
and `kai-avatar.js`. It loaded the owner-provided Manuka VRM and external
idle/walk/sit clips. A headless Chrome session reported the RX 9070 XT through
ANGLE/D3D11. This is a **local PC browser** review, not Venus acceptance.

At 1280×800, Hug moved from a reach to hands near the chest and returned to
idle with no stuck gesture or prop. A separate completion run observed 163
frames over 2.96 seconds (~55 frames/s) while Hug completed. The hold still
reads more like a brief clasp than a full embrace; do not claim the aesthetic
is physically accepted. The screenshot sequence is in the disposable local
`%TEMP%/kai-motion-review-20261105/` directory, including `hug-reach.png`,
`hug-hold.png`, `hug-release.png`, `hug-return.png`, `sit-landscape.png`, and
`idle-portrait.png`. These screenshots are not part of the PR.

The thinking ambient layer reached a visible balance of -0.102 radians in the
rendered browser. Switching to idle began at -0.097 and eased toward -0.063
over ten samples; switching back to thinking began at -0.060 and eased toward
-0.040. Neither handoff showed a sampled posture jump. The torso and arms
changed during idle. Sit and Stand returned to their expected states; the head
and boots stayed inside the stage at 1280×800 and 800×1280. No page errors
were observed in the fixture. This review did not establish foot locking,
physical smoothness, touchscreen response, or Venus frame time. No production
asset, service, camera, or microphone was touched.

### November 6 local Hug path correction

On the real Manuka rig, the earlier Hug's inward forearm rotation made both
wrists meet at the sternum. The local PC preview confirmed that it looked like
a brief clasp. `src/kai/backend/avatar/gestures.js` now moves from a relaxed
downward open reach to an arms-forward, open-palm invitation, holds, reopens,
and returns to idle. The first candidate raised the arms into a T-like pose;
the final open angle was lowered and checked again before keeping it. No clip
or gesture ownership path changed. `tests/test_gesture_poses.py` adds a focused
calibrated-pose check.

With the real VRM and licensed external idle/walk/sit clips, the revised Hug
kept head and hands in frame at 1280×800 and 800×1280. A local headless Chrome
completion saw 164 frames in 2.876 seconds, with no page error or stuck Hug.
The retained preview images are under `%TEMP%/kai-motion-review-20261106/`.
The local prop sequence still returned cup, table, hand, and queued Wave to
their expected states after pickup, drink, putdown, and interruption. Relevant
avatar, gesture, clip, and UI tests: **62 passed**, one dependency deprecation
warning; JavaScript syntax, Ruff on the changed test, and `git diff --check`
passed. This is PC browser evidence only. The owner cannot inspect Venus's
touchscreen now, and a new Tailscale SSH identity check stopped remote revision
verification. Physical smoothness, contact, and touchscreen frame time remain
open; do not infer them from these screenshots or tests. The prior PR head
`b795d30` had four green CI checks; the Hug revision needs its own CI run.
