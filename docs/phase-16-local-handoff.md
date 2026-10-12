# Phase 16 local handoff — 2026-10-11

The code remains local and uncommitted at this checkpoint. Earlier Phase
13–15 changes are preserved. The owner requested a later Venus deployment;
no Gaming PC command, model operation, service restart, mount, push, or
deployment has yet been performed.

## Reviewable change

- Cross-day context uses the existing memory/turn/summary tables. Recalled
  records and excerpts carry origin, source, and date. Irrelevant memories no
  longer fill spare context slots; only confirmed preferences may do that.
- `PUT /memory/{id}` corrects a record, and `GET /memory/export` returns all
  retained long-term records with evidence and origin. Forgetting or correcting
  a conversation-derived memory tombstones its source for automatic retrieval,
  removes other memories from that source, and rejects later direct
  summarization/distillation of that source. The original chat transcript is
  separate and may be deleted through the existing conversation endpoint.
- Opt-in follow-ups use `tasks`, the existing `offer_followup` scheduler action,
  and the shared SQLite database. Default is off; quiet hours 22:00–08:00,
  12-hour minimum interval, five-minute conversation-idle interval, and idle
  device activity gate. Claims and choices are persisted. The home page offers
  Talk now, Snooze, Dismiss, and Don't bring this up again, and has controls to
  create, review, and clear scheduled topics. An exact browser phrase,
  “Remind me tomorrow to …”, schedules 09:00 local time. Follow-ups can be
  linked to that user-request conversation, so a corrected or forgotten
  source disables the offer before it appears again. Follow-ups can be
  configured through `PUT /followups/settings`; `GET /followups` shows settings
  and all requests. Cookie scope is limited to these follow-up controls; memory
  mutation/export and action approval still require the bearer token.

## Local evidence and limits

The new tests cover provenance, topical recall after a new conversation,
correction, forgetting, export, source suppression, opt-in and quiet/activity/
frequency gates, idempotent creation/claim/talk, snooze, dismiss, disabled
state after reopening SQLite, and normal continuation after Talk now. Existing
same-day restore/New chat and bearer-boundary tests are included in the focused
run. These are in-process or mocked; no physical hardware was exercised.
The combined focused run passed 72 tests with one stale consolidation-action
assertion deselected. That assertion was updated to match the current action
boundary and passed in a separate 21-test run. A separate memory file-permission
test fails on Windows because it asserts Unix mode bits. Scoped Ruff,
`git diff --check`, browser JavaScript syntax, and mypy on the new route,
context, and task code passed. A broader mypy call still reports the existing
`sorted(..., key=ranks.get)` type issue in semantic memory retrieval.
An additional five-test run passed after diary suppression was added. The
final focused Phase 16, continuity, and login run passed 56 tests. A full
Windows suite was started, then stopped early because it would take much
longer. The first Linux deploy test gate collected 2,304 tests and passed 320
in 15 minutes before it was intentionally interrupted, with no backend
restart. For this rollout, `KAI_TEST_SCOPE=phase13-16` selects the 27 test
files that cover the accumulated changes; the deploy script retains the full
suite as its default. The focused Linux result must be recorded separately
from the incomplete full-suite result.

Open local scope: the deterministic “tomorrow” phrase applies to the home page
only and defaults to 09:00; broader natural-language scheduling needs an
explicit, testable parser or user-approved tool. System-status-change and
unfinished-task triggers are not auto-promoted to personal prompts; those can
be added after their data sources and user opt-in are defined. The browser
records Talk now into a new conversation; a process crash between creating
that conversation and saving its id may leave an `accepting` follow-up needing
manual repair. Avoid claiming exactly-once completion in that crash window.

## Venus pre-deployment evidence

The prior Phase 14 handoff reports `backup-recent` failing, `/srv/ai` needing
the real disk mounted, and Venus SSH port 22 timing out despite a Tailscale
DERP ping. Those are historical observations, not current measurements. A
read-only SSH attempt on 2026-10-11 reached Tailscale SSH but required an
additional interactive identity check. After the owner completed that check,
`findmnt` verified the real `/dev/sdc` ext4 disk at `/srv/ai` with expected
UUID `c6b3cf71-3e2d-4cab-b294-1d5f0e57ff5e`. With that mount verified,
`kai-backup.service` completed successfully and wrote
`/srv/ai/backups/kai-data-20261011-170301.tar.gz`. Its `memory.db` was
extracted to an isolated temporary directory; `PRAGMA integrity_check` returned
`ok` and `sqlite_master` contained 76 entries. The temporary restore was
removed. This verifies that archive's SQLite data, not a live restore over
the production database. Do not create `/srv/ai/backups` on the root disk.

The runtime checkout was at `74f7443`; a later pre-deploy status showed five
older kiosk/UI edits in that checkout. They were preserved in
`~/kai/pre-phase16-runtime-20261011.patch` and the named Git stash
`pre-phase16-runtime-20261011`, leaving the checkout clean for the guarded
deploy. The separate Venus dev checkout was left alone. The prior operator
script was saved as `~/kai/deploy.sh.pre-phase16-20261011`; the reviewed
`KAI_SKIP_WARMUP` version was installed and passed `bash -n`.
`kai-backend.service` was active
at the pre-deployment check, but this does not prove API health, GPU placement,
generation speed, or Gaming PC state. The runtime `.env` has
`KAI_NODES=gaming-pc=ollama@http://100.114.70.81:11434`; the reviewed
vision-only config requires changing only that value to
`gaming-pc[vision-only]=ollama@http://100.114.70.81:11434` before restarting.
Back up `.env` first. The deploy script now accepts `KAI_SKIP_WARMUP=1`
to skip explicit model and voice requests. The documented deploy path pulls
the pushed commit, runs the selected Linux test gate,
and restarts the active backend only if tests pass.

After deployment, check `/health`, follow-up defaults and the Phase 16
acceptance scenario. Venus GPU placement/speed and physical microphone/audio
calibration remain unverified. Confirm Gaming PC vision-only without loading
or unloading its resident model. See `deploy/README.md` and
`docs/phase-14-local-handoff.md` for prior blockers and runbooks.
