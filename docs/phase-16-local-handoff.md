# Phase 16 implementation and deployment handoff — 2026-10-11

The accumulated Phase 13–16 changes were committed, pushed, and deployed to
Venus at `9ee812f`. Earlier uncommitted work was preserved in those commits.
No direct Gaming PC command, disk mount, firewall/network change, or manual
model load/unload was performed. Venus's backend was restarted by the
documented deploy script after its Linux test gate passed.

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
`kai-backend.service` was active at the pre-deployment check, but that alone
did not prove API health, GPU placement, generation speed, or Gaming PC state.
Before rollout, the runtime `.env` had
`KAI_NODES=gaming-pc=ollama@http://100.114.70.81:11434`; the reviewed
vision-only config required changing only that value to
`gaming-pc[vision-only]=ollama@http://100.114.70.81:11434` before restarting.
The deploy script now accepts `KAI_SKIP_WARMUP=1`
to skip explicit model and voice requests. The documented deploy path pulls
the pushed commit, runs the selected Linux test gate,
and restarts the active backend only if tests pass.

## Deployment and live checks

The `.env` original was saved as `~/kai/app/.env.pre-phase16-20261011`, and
its `KAI_NODES` line now declares `gaming-pc[vision-only]`. The prior operator
script was also saved as `~/kai/deploy.sh.pre-focused-20261011` before the
focused-test option was installed. The deploy command was
`KAI_TEST_SCOPE=phase13-16 KAI_SKIP_WARMUP=1 ~/kai/deploy.sh`. It finished at
`9ee812f` after **526 passed, 11 skipped, 1 warning** in 9:08, restarted the
backend to `active`, and skipped explicit chat and voice warm-up. The full
2,304-test suite was not completed; its earlier 320 passing tests are not a
full-suite pass.

The live `/health` response reported `status: ok`, `checks_state: skipped`,
one skipped check and no failing checks. The skip was `language-holds` because
no exchange in the preceding 24 hours recorded its language. `backup-recent`
reported the new archive as passing. `node-present` reported local serving and
`gaming-pc: BrainError`; this does not establish Gaming PC health. No fresh
GPU placement or speed benchmark was performed. `GET /followups` with the
existing bearer token reported follow-ups disabled, 22:00–08:00 quiet hours,
12-hour minimum interval, available activity, and zero scheduled rows.
Unauthenticated `GET /followups` and `GET /memory/export` each returned 401;
authenticated memory export returned the expected `memories` envelope without
printing personal contents. `GET /nodes` reported the Gaming PC role as
`vision-only`; its cached status was `unknown` after restart, so that does not
prove model residency. The runtime checkout was clean after deployment.

The interactive acceptance scenario remains for the owner: enable follow-ups,
ask “Remind me tomorrow to check the camera,” then verify next-day context,
Talk now, Snooze, Dismiss, topic disable, correction/forgetting, and export.
Physical voice calibration, Venus GPU placement/speed, and Gaming PC workload
state remain unverified. The role is configured vision-only, but Gaming PC was
not accessed directly. See `deploy/README.md` and
`docs/phase-14-local-handoff.md` for prior blockers and runbooks.
