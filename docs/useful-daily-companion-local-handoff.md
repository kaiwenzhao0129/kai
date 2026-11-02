# Useful Daily Companion — local increment (2026-11-01)

## Release state

PR #232 repaired the repository lint/type baseline without disabling checks
and merged as `e3926e0`. PR #231 then passed all four GitHub CI jobs and merged
as `df4e70d`. Its final live change gives System Status touch-sized **Return
to Kai** and **Refresh** links, including a refresh that works without JS.
Venus deployed `df4e70d` through the documented `~/kai/deploy.sh` on November
2. Its full host gate reported **2344 passed, 43 skipped, 1 Starlette warning**
in 43:06, then restarted the backend and warmed chat and voice. Post-deploy,
the runtime checkout was clean at `df4e70d`, the backend and kiosk were active,
and `/srv/ai` remained mounted from `/dev/sdc`. In the signed-in PC browser,
both Status links rendered and worked; Refresh returned to `/console`, and
Return to Kai opened `/`. This is PC web verification, not physical touchscreen
acceptance.

The backup taken before deploy was
`/srv/ai/backups/kai-data-20261102-125340.tar.gz` (SHA-256
`0a567182b4609eb8daaec46558df2c96e62d23f3b19c3def206a4f7cda0c1cba`).
It was restored to an isolated temporary directory, and SQLite integrity was
`ok` for all four archived databases. The restricted runtime configuration
backup was `/srv/ai/backups/kai-runtime-config-20261102-205405.tar.gz` (SHA-256
`735a50700b8111fefcd42a4bf2435fcac972fd49450f301350b5e974a9981354`).
Rollback is to revert the merged commits through a reviewed PR and rerun the
documented deploy script; the archives are available if data or config recovery
is needed. No schema change was deployed in this release.

Live `/health` was HTTP 200 with one skipped and zero failing checks. The
signed-in Status page identified the skipped `language-holds` check: no
language-tagged exchange in the last 24 hours. It correctly displays **Checks
incomplete**, not healthy. Its `node-present` evidence says Venus serves chat,
while the Gaming PC lists no runnable completion model. This is an observation
at the recorded check time, not a claim that the Gaming PC generated a turn.

The existing dirty `kai-consumer-release` checkout and its untracked motion,
room, and status work remain untouched. This increment is isolated on
`feat/kai-learning-pause` from `d1e36ac`. A separate isolated release worktree
was returned to its clean PR head after a mechanical lint-format trial. That
trial was saved as a local draft patch under `%TEMP%`; it was not committed,
pushed, or deployed.

## What exists and what changed

Kai already has nightly conversation distillation, inferred versus confirmed
memory records, source/time/evidence, a bearer-protected confirmation endpoint,
correction, forgetting, export, same-day conversation continuity, and opt-in
follow-ups with quiet hours and snooze/dismiss/disable. Idle/walk/sit clips and
procedural fallback exist locally and were previously deployed. Physical motion
quality remains unverified.

This increment exposes the existing `recall` gate in Settings as **Pause saved
context in this browser**. It persists in browser local storage and applies to
typed and voice chat. It does not stop the chat history or the separate
follow-up controls. The memory review now offers **Yes, remember this** only on
unconfirmed inferred records. It calls the existing token-protected endpoint;
correction and forgetting remain separate. No memory contents were read or
modified in a live system.

Changed files: `src/kai/backend/home_page.py`,
`tests/test_memory_pause_ui.py`, `tests/test_phase22_memory_ui.py`, and this
handoff.

A second local privacy increment removes saved text and query excerpts from
the memory module's info/debug logs. Embed/distillation failures now log a
class or generic reason instead of an exception that could echo private text.
It changes only diagnostics, not memory contents, retrieval, or retention.
The synthetic-record regression test asserts those strings are absent from
captured logs.

A third local diagnostic pass removes spoken text from Piper and GPT-SoVITS
timing logs and removes the unmatched user prompt from tool-selection logs.
Synthetic speech and tool-selection tests assert that the raw text is absent
while the normal operations still complete. Other application diagnostics may
still need a privacy review before claiming that all logs are content-free.

A fourth pass removes direct query, plan goal, task name/result, approval
summary, and stream/error detail text from common application logs. The user
still receives the relevant result or error through the existing response;
only diagnostic logging changed. Synthetic regression tests cover conversation
search, task execution, and the confirmation boundary. Exception messages in
other components still warrant a broader privacy audit, so this is not a claim
that every possible traceback is free of user text.

## Validation and remaining work

- `pytest tests/test_memory_pause_ui.py tests/test_phase22_memory_ui.py
  tests/test_memory_confirmation.py tests/test_backend_memory.py -q`:
  **35 passed, 1 skipped** (Playwright browser fixture unavailable), one
  existing Starlette/httpx deprecation warning. The pause test verifies
  persistence and that `recall=false` omits a relevant saved memory.
- Earlier focused context and UI selection: **16 passed, 1 skipped**, same
  warning. Node syntax for the home script, targeted Ruff for the changed test
  files, and `git diff --check` passed. Full Ruff and mypy still fail on the
  pre-existing repository baseline described above.
- The added privacy log test passed with the other two pause tests (**3 passed**).
  The memory module still has unrelated pre-existing Ruff line-length and
  formatting failures; no linter rule was disabled.
- `pytest tests/test_voice.py tests/test_context.py -q`: **71 passed**, one
  existing Starlette/httpx warning. `git diff --check` passed. Targeted Ruff
  reports three pre-existing diagnostics in `speech/voice.py` (import order,
  line length, and SIM105), which the separate CI hygiene PR addresses.
- PR #232 and PR #231 are merged and the Status actions are deployed as
  `df4e70d`. The learning/privacy increment in draft PR #233 remains local to
  its branch, unmerged and undeployed; physical acceptance has not occurred.
- Privacy log follow-up: `pytest tests/test_tools_conversations.py
  tests/test_tasks.py tests/test_tools.py tests/test_orchestrator.py
  tests/test_backend_tools.py -q -k 'not test_symlink_escape_is_refused'`:
  **137 passed, 1 deselected**, one existing Starlette/httpx warning. The
  deselected symlink test requires a privilege unavailable on this Windows
  machine; Linux CI retains it. Full Ruff, format (442 files), mypy (176 source
  files), and `git diff --check` passed on the updated branch.
- Browser confirmation rendering was updated in the existing Playwright test,
  but that test skipped locally. Verify the confirmation action with a
  disposable record and an authenticated backend before release.
- On November 2, a separate local PC browser fixture loaded this draft's
  rendered home page and the existing Manuka avatar assets at `127.0.0.1:8891`.
  Settings → Room → Review saved memories exposed the pause checkbox and
  explained that it affects saved context in this browser, not today's chat or
  follow-ups. Checking it, reloading the page, and reopening the panel showed
  it still checked; it was then unchecked in the fixture. The admin-token field
  and disabled export control were visible. The fixture had no backend or
  private records, so confirmation, correction, forgetting, and later answers
  were not exercised in that browser. Offline status appeared unavailable,
  rather than healthy. The avatar was visible beside the open settings panel
  at the browser's 1280×720 viewport; a still frame does not verify motion.
- A second localhost fixture at `127.0.0.1:8892` served the same page with a
  disposable, in-memory inferred record and a mock token-protected memory
  endpoint. In the PC browser, Load showed the inferred record; **Yes,
  remember this** changed its label to explicit; correction updated its text;
  Forget removed it from the list; and closing Settings cleared the token
  field. These were simulated browser/backend interactions with fictional
  text. They do not prove cross-device persistence or live memory behavior.
- Natural conversational confirmation prompts, interest/routine extraction,
  scheduling from confirmed interests, and motion tuning are still open. Avoid
  deriving personal facts or check-ins from unconfirmed records. Do not claim
  physical smoothness from the existing fixture screenshots.

The PC browser also opened the **October 29** local Manuka fixture with its
licensed idle/walk/sit clips. Idle showed relaxed arms rather than a T-pose;
Walk changed her pose and position and returned to standing; Sit reached a
seated pose with the boots near the stage edge. This fixture predates the later
November 1 pose correction and has no backend feed. A few sampled frames do
not establish loop smoothness, planted feet, or the current deployed pose, so
no motion constants or clip assets were changed on that evidence.

## Next acceptance sequence

1. Review draft PR #233 in a PC browser with disposable inferred data:
   pause and refresh; confirm an inferred record; correct/forget it; verify the
   authorization boundary and later answers. Do not use a real personal record.
2. Only after PC acceptance, reload the signed-in Venus kiosk and inspect two
   full idle loops, walk/sit/stand, gesture and cup interruption, rest/quiet and
   reduced motion, framing, foot contact, and frame time on its display.
