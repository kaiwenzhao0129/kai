# Useful Daily Companion — local increment (2026-11-01)

## Release state

PR #231 (`a653d20`) adds the touch-sized System Status actions. Its two-file
diff passed `tests/test_backend_console.py` locally (18 passed). GitHub CI lint
is failing on repository-wide baseline issues: the PR head and its base each
have 223 Ruff diagnostics, 56 files that the current Ruff would reformat, and
six local mypy errors. The other PR jobs were still running at the last check.
The release gate is **not green**, so no merge or deployment was attempted.
Venus was checked read-only: runtime `1636325`, `/dev/sdc` mounted at `/srv/ai`,
user-scoped backend and kiosk active, and `/health` HTTP 200. `/console` requires
authentication. The PR actions have **not** been verified live.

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
- PR #232 isolates repository-wide lint and type cleanup. Its local Ruff,
  format, and mypy checks passed; GitHub lint is green, while its full test
  jobs remain pending. PR #231 is still unmerged and its lint check remains red
  against the old base. No deployment or physical acceptance occurred.
- Browser confirmation rendering was updated in the existing Playwright test,
  but that test skipped locally. Verify it in a PC browser before release.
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

1. Repair the repository lint/type gate in a reviewed, separate increment,
   finish PR #231 CI, verify a fresh `/srv/ai` backup and rollback, then deploy
   through `~/kai/deploy.sh`. Confirm Return to Kai and Refresh on the signed-in
   PC web Status page.
2. Review this memory increment in a PC browser with disposable inferred data:
   pause and refresh; confirm an inferred record; correct/forget it; verify the
   authorization boundary and later answers. Do not use a real personal record.
3. Only after PC acceptance, reload the signed-in Venus kiosk and inspect two
   full idle loops, walk/sit/stand, gesture and cup interruption, rest/quiet and
   reduced motion, framing, foot contact, and frame time on its display.
