# Phases 14–21 — Trustworthy daily use

Planning baseline: 2026-10-09, following the owner's roadmap and the
[Phase 13 local handoff](../docs/phase-13-handoff.md). Status notes below
identify subsequent implementation and live evidence separately from the
remaining plan. Earlier Phase 13 work was preserved in the Phase 16 rollout
commits. No additional subsystem is proposed.

Priority: **reliability → voice → cross-day memory → ambient vision →
console and optional reasoning → crafted interface → routines → richer embodiment**. Local inspection, small fixes, and focused tests may
prepare later phases, but live acceptance proceeds in this order. Phase 13's
physical touch/avatar checks are still open.

## Standing boundaries

- The roadmap itself does not authorize machine changes. The owner separately
  authorized the Phase 16 Venus deployment recorded in its handoff; future
  model loads, disk mounts, network/firewall changes, or live benchmarks still
  require the appropriate separate authorization.
- Venus must remain useful without the Gaming PC. Its deployed Phase 17 role
  remains `vision-only`; Phase 18 prepares a separately enabled `vision-deep`
  role for user-invoked reasoning. No model is loaded by this local change.
- Action approval and memory mutations retain the existing bearer-token
  boundary. Routines may prepare proposals, never approve themselves.
- Do not invent or synthesize personal voice-reference recordings. Frames
  remain transient by default. Reuse existing memory, scheduling, routing,
  observability, voice, and companion paths.
- End each phase with a real user scenario, measured evidence, and a tested
  recovery path. Record test time, revision, configuration, sample count,
  failures, and unresolved limits; distinguish local tests from live results.

## Phase 14 — Reliability you can trust

**Outcome:** health reflects actual state, and each operational failure has a
usable recovery path.

Start by reconciling existing health behavior with its tests: passing, failing,
stale, skipped, and unavailable must remain distinguishable, with measurement
age and reason visible. API presence must not imply generation ability or
correct GPU placement. A scoped satellite probe must not undo workload gating.

The first authorized machine session should restore reliable Venus admin
access, then identify and mount the real Kai backup disk before running
`~/kai/deploy/kai-backup.sh`. Verify the destination is a separate filesystem;
never substitute a root-disk directory. Restore a backup into an isolated
scratch location, check SQLite integrity and representative records, and leave
the live data untouched. The separate Jellyfin disk remains out of scope.

Known blockers, carried forward rather than re-probed: Venus `/health` reported
only `backup-recent` failing; `/srv/ai` lacked the real backup mount; Tailscale
ping answered through DERP while SSH port 22 timed out.

**Acceptance scenario:** ask for health, inspect its evidence, complete the
backup/isolated-restore exercise, and chat while the satellite is unavailable.
Record archive age, restore verification, connection success, serving node,
model residency/placement, and measured warm generation speed. Use injected
failure tests locally; do not disconnect hardware as an unapproved test.

**Recovery:** document a verified alternative admin path, preserve original
mount/config state, and ensure a missing backup disk causes an explicit failure
without writing to the system disk. Satellite loss leaves Venus chat usable.

References: [observability](../docs/observability.md),
[machines](../docs/machines.md), [nodes](../docs/nodes.md),
[backup operations](../deploy/README.md).

## Phase 15 — More natural, interruptible voice

**Outcome:** responsive speech, reliable interruption, and mood expression when
the required recordings exist.

Instrument the existing route before optimizing it. Distinguish submit/end of
user speech → first audible sample, submit → final audible sample, and
interruption signal → silence. Separately record recognition, text generation,
synthesis, and playback delay; report warm/cold samples and p50/p95 with sample
counts. Confirm what the live browser actually plays. Submitting complete
clauses while text streams is not proof of incremental audio playback within
one synthesis request.

Reuse the current splitter, playback queue, cancellation, and fallback. Obtain
owner-provided happy/sad/angry WAVs, 3–10 seconds each, with exact UTF-8
transcripts and language sidecars where needed. Verify mount paths and persona
precedence. Test the upcoming microphone/speakers for echo, recognition errors,
false interruptions, and speech overlap when the hardware is available.

**Acceptance scenario:** ask a multi-sentence question, interrupt during speech,
then ask another. The old reply must not resume from queued audio. Measure the
three timings independently and compare proposed changes against the same
baseline utterances. A missing mood clip retains the default voice; SoVITS
failure uses Piper only for a supported language, otherwise text remains usable.

**Recovery:** retain the known working voice configuration, cancellation and
text path; revert a tuning change if recognition, intelligibility, latency, or
chat placement regresses. See [speech](../docs/speech.md).

## Phase 16 — Memory that carries across days

Deployed to Venus at `9ee812f` (2026-10-11): provenance-labelled cross-day
context, correction/forget/export, source tombstones for automatic recall,
and opt-in task-backed interactive follow-ups. A real backup archive and its
isolated SQLite restore passed integrity checking. The interactive acceptance
scenario, Gaming PC state, GPU placement/speed, and device calibration remain
open; see
[`docs/phase-16-local-handoff.md`](../docs/phase-16-local-handoff.md).

**Outcome:** useful continuity with visible provenance and user control.

Cross-day retrieval now uses the existing memory and summary store. Recent
conversation summaries enter the prompt only when the user explicitly asks to
resume a previous chat; topical recall carries labelled source and date. This
limits irrelevant personal context without replaying entire transcripts.

Expose source conversations, explicit versus inferred status, and last-use
information only where recorded reliably; show unknown rather than inventing a
timestamp. Make correction, forgetting, and export discoverable, preserving
confirmation and approval boundaries. Verify forgotten sources are not
re-distilled into memory. Exports are deliberate user actions with clear scope.

**Acceptance scenario:** resume yesterday's topic, inspect one recalled fact,
correct it, forget another, export the chosen records, and ask an unrelated
question. Evaluate relevant recall, incorrect recall, and inappropriate recall
using representative user-approved questions, including negative cases.

**Recovery:** missing summaries do not block a new conversation; disable a
faulty summary presentation without losing stored turns. Any schema change
requires a verified backup and migration/recovery plan before live use. See
[memory](../docs/memory.md).

## Phase 17 — Useful ambient vision

**Deployed to Venus at `24f9180` (2026-10-12):** See
[Phase 17 local handoff](../docs/phase-17-local-handoff.md). Camera status now
distinguishes disabled, user-paused, busy, unavailable, unknown, stale, and
ready. Transient descriptions are deduplicated in memory, with no frame archive.
The same slice adds conservative companion controls, voice speed, and a shared
daily chat pointer to support the requested embodied experience. Local tests
pass; physical camera, touch, GPU telemetry, and cross-device acceptance remain
open. The Venus workload endpoint timed out after deployment, so live camera
observation stayed fail-closed. Phase 16 stays complete.

**Outcome:** relevant environmental observations without a silent video archive.

Build on the existing PC-only camera workload gate and transient frames. Show
whether observation is enabled, paused, busy, stale, or unavailable, with its
last observation time and reason. Provide obvious touch controls for pause and
disable. Favor short observations of useful changes over repetitive narration.

**Acceptance scenario:** observe a relevant scene change, pause observation,
then exercise busy-PC and unavailable-PC cases. Record observation latency,
duplicate/noisy descriptions, pause behavior, and continued Venus chat
availability. Verify no frames are persisted by default and no paused work is
silently replayed after recovery.

**Recovery:** fail closed on unknown workload state, retain manual pause, and
leave chat unaffected. Do not load a chat model to repair vision. See
[vision](../docs/vision.md).

## Phase 18 — Deep Think node and console clarity

**Deployed to Venus at `294d311` (2026-10-12):** See the
[Phase 18 local handoff](../docs/phase-18-local-handoff.md). This phase is
inserted before routines. Deep Think remains disabled by default after deployment;
its live GPU and workload acceptance is still open.
The console reports separate machine status and workload uncertainty. Ordinary
chat stays on Venus. Deep Think is user-invoked and disabled by default; a
future live enablement requires an explicit role/configuration change and a
verified PC workload endpoint. No model or machine state changed in this slice.

**Acceptance scenario:** review Venus and Gaming PC cards, simulate stale and
unavailable telemetry, then invoke Deep Think with the PC idle, busy, unknown,
and offline. Confirm the result returns to the same Kai conversation, a fallback
is visible, vision and reasoning do not overlap, and approvals stay token-only.
Do not call this complete until the physical dashboard and GPU policy are
checked on the actual machines.

## Phase 19 — Kai's room and operations book

**Deployed through header fix `3d32aad` (read-only runtime check 2026-10-13):** See the
[Phase 19 local handoff](../docs/phase-19-local-handoff.md). The home and console
share an original game-inspired visual language. Kai's avatar stays central,
chat opens on request, and configuration moves into a separate room menu.
The console retains Overview, Systems, Activity, and Approvals, with explicit
observation ages and distinct workload evidence. The runtime revision and active backend were checked read-only. Physical
touchscreen calibration remains open.

**Acceptance scenario:** on the actual ten-inch display, use portrait and
landscape layouts to open and close chat, pet/feed/hug Kai, change voice and
camera settings, read system and approval status, and deliberately invoke a
Deep Think request. Verify touch reach, avatar rendering, live data ages,
contrast, interruption, and safe fallback on busy/unknown/offline PC states.

## Phase 20 — Companion presence, motion, and room information

**Local implementation (2026-10-13), not deployed:** See the
[Phase 20 handoff](../docs/phase-20-local-handoff.md). Enlarged responsive scene,
layered room, configurable clock, connection freshness, gesture crossfades,
and interruption recovery reuse the existing pipeline. Bounded routines move
to Phase 21; physical motion acceptance remains open.

**Outcome:** gestures, gaze, posture, and expression match what Kai says.

Tune on the actual character and touch monitor: hand/object contact, cup scale,
mouth alignment, seated/standing poses, gaze, timing, and interruptions. Add
tested animation clips only where procedural motion remains inadequate.
Speech/mood express intent; the companion layer continues to own raw animation.
Touch is primary on Venus, while keyboard and mouse remain usable.

**Acceptance scenario:** pet, feed, hug, drink, change posture, interrupt speech,
and switch layouts in portrait and landscape. Observe transitions, clipping,
prop ownership, frame time, and input responsiveness on the real rig; numerical
pose tests alone cannot certify naturalness.

**Recovery:** retain procedural fallbacks and the prior asset/config set. A
missing or invalid clip must not break the avatar or chat. See
[embodiment](../docs/embodiment.md).

## Phase 21 — Bounded personal routines

**Outcome:** dependable preparation without unreviewed external changes.

Start with read-only health/calendar/reminder briefings using existing
connections and scheduler. Inspect existing routine and run history before
adding anything. Show what ran, its data sources/freshness, what it proposed,
and what the user approved. A source outage must not become invented news.

**Acceptance scenario:** run one morning briefing, then test a missed schedule,
stale data, an offline service, and duplicate triggers. Verify one intended run
or an explicit skipped/missed record, no duplicate side effects, and no mutation
without the existing valid approval. Define catch-up behavior per routine;
never replay a stale approved action merely because connectivity returned.

**Recovery:** disable the affected routine, preserve its run evidence, and allow
an explicit safe retry. Do not add a second scheduler or independent approval
system. See [tools](../docs/tools.md).

## Phase 22 — Trusted conversation context and memory controls

**Local implementation, not deployed:** See the
[Phase 22 handoff](../docs/phase-22-local-handoff.md). Kai's existing context
builder continues to combine recent turns, relevant saved memories, confirmed
preferences, and requested cross-day summaries. Inferred recollections are
labelled tentative. Stream and ordinary chat responses carry the saved records
offered to the model, and the home chat presents an optional context cue. The
Room privacy settings now let the owner review, correct, forget, and export
individual memories through the existing bearer-protected endpoints. No
cookie mutation permission or separate store was added.

**Acceptance scenario:** on Venus, ask about a saved topic and an unrelated
topic; inspect the context cue, correct and forget a record, and verify the
change in a second signed-in browser. Reload the same-day chat, start a new
chat, and test unavailable memory storage without a false recollection. With
the Gaming PC safely available, compare an ordinary reply and Deep Think for
the same topic without assuming which node answered. Physical microphone,
speaker, and touchscreen behavior remain separate checks.

**Recovery:** leave memory disabled or unavailable without claiming it is
empty; preserve the token-only write boundary. Review the local diff and
runtime configuration before any later deployment.

## Model and VRAM experiments

Spare VRAM is not a utilization target. The recorded Qwen3:14B baseline is
about 65.7 tok/s at 16K with FlashAttention and q8 KV; the documented 32K run
fell to 10.2 tok/s. These remain historical evidence, not current live results.

Only in an authorized machine session, compare Rocinante/quantization or GPU
voice one variable at a time. Measure useful response quality, first response,
steady generation, placement, and voice latency together, including cold start
and both voice/chat loading orders. Keep a change only if it improves daily
use without displacing chat onto the CPU. Preserve the previous configuration
and resident-model policy for rollback. See [brain](../docs/brain.md) and
[speech](../docs/speech.md).

The next live acceptance slice is Phase 17's camera, workload, touch, and
cross-device checks on the actual devices. This local work does not change
Phase 14's recorded evidence or authorize a deploy.
