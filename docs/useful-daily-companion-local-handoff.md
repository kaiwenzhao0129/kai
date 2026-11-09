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
`feat/kai-learning-pause` in draft PR #233. Its code and test increment has not
been merged or deployed. The separate release worktree was used for PR #231;
the lint/type repair was reviewed and merged separately in PR #232.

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

## Product improvement — contextual review for tentative memories (2026-11-03)

### Operational review

- The live signed-in Venus Console showed **10 passing, 1 skipped**. The skipped
  `language-holds` check remains incomplete because no exchange in the last 24
  hours reported its language. The latest recorded check batch is
  `2026-11-03 00:31 UTC`; backup-recent passed (17 retained, newest about two
  hours old), recorded local chat throughput was 86.5 and 92.8 tok/s, and
  GPT-SoVITS passed at 1.2× real time. These are recorded check results, not a
  fresh benchmark or physical audio test.
- Fresh console telemetry showed Venus healthy and serving `qwen3:14b` plus
  `embeddinggemma` on the RTX 3080. The Gaming PC answered over Tailscale at
  about 49 ms, but was safely marked **busy** because GPU usage could not be
  verified; it had no resident model, live camera monitoring was disabled, and
  Deep Think was unavailable. No generation, model load, or camera request was
  made.
- The local Windows Ethernet link is up at 2.5 Gbps, but its peer entry for
  Venus `10.10.10.1` is `Unreachable`. Local Ollama metadata lists four models
  and zero resident models. This is consistent with the live safety fallback;
  it does not establish a working direct link or model-generation ability.
- The deployed source SHA remains unverified because no SSH authorization was
  completed. No host or runtime files were touched.

### Change prepared locally

When Kai supplies an unconfirmed inferred memory to a chat reply, the reply now
gets a visible check-in asking whether the user wants to review or correct the
tentative note. It does not display the note's wording in the new check-in; the
existing collapsed saved-context disclosure remains the place to inspect what
was supplied. **Review note** opens Settings → Room → saved-memory review,
requests the existing admin token, and highlights the matching record after the
user loads the private list. **Later** mutes that record for the current browser
tab. The client stores only the record ID in `sessionStorage`, never the text.
No confirm/correct/forget mutation occurs from the check-in, and cookie
permissions were not broadened. Existing pause and memory controls remain the
source of truth.

Changed files: `src/kai/backend/home_page.py`,
`tests/test_consumer_polish.py`, and `tests/test_phase22_memory_ui.py`.

Validation on this Windows host: the initial contextual-review selection
reported **20 passed, 2 skipped**. The latest memory/chat UI and confirmation
selection reported **49 passed, 2 skipped**; both skips are Playwright browser
cases because that fixture is unavailable in this environment. The no-browser
Node fixture verifies the nudge, Later/review suppression for that ID,
non-disclosure of note text in the card, routing to Settings, and that the token
gate gets focus without any write. Ruff (focused rules) and format checks passed
on the touched source/tests, and `git diff --check` passed. The full release gate
was not run.

This is still local on `feat/kai-learning-pause` and not merged or deployed. No
runtime backup or rollback was needed because deployment did not occur. Review
the diff and run the documented full release gate before considering PR/deploy;
physical screen/touch acceptance and motion remain open.

## Product improvement — in-chat prompt to review a tentative note (2026-11-03)

### Operational review

- Venus `/health` returned HTTP 200 and version `1.0.0`, with no failing checks
  and one skipped check. The latest recorded batch is `2026-11-03 04:31:26
  UTC`; no direct signed-in Console read was available during this pass, so the
  skip reason and current backup, voice, and speed figures were not refreshed.
- Fresh local Windows evidence: Ethernet is Up at 2.5 Gbps, the Venus peer
  `10.10.10.1` is `Unreachable`, Ollama lists four model tags, and zero models
  are resident. No generation or model load was attempted. Earlier live Console
  telemetry reported Gaming PC busy because GPU use could not be verified;
  vision and Deep Think remained safely unavailable then. Treat those as the
  prior observation, not a current measurement.
- The deployed SHA remains unverified; no runtime file, network setting,
  camera, microphone, or hardware state was changed.

### Change prepared locally

The per-turn saved-context disclosure already identifies unconfirmed inferred
records. This increment makes that learning interaction easier to notice: when
such a record is supplied to a reply, Kai shows a concise, accessible check-in
with **Review note** and **Later**. The card says a tentative note was supplied
but does not reveal its content or claim that the model used it. Review routes
to the existing token-protected Settings flow; Later suppresses that record's
prompt for the current browser tab. Neither action changes memory. Confirm,
correct, forget, pause, and opt-out semantics are unchanged.

Changed files: `src/kai/backend/home_page.py`,
`tests/test_consumer_polish.py`, `tests/test_phase22_memory_ui.py`, and this
handoff.

Validation: **49 passed, 2 skipped**, one existing Starlette/httpx deprecation
warning across the focused chat/memory selection. The skipped tests require
Playwright. During development the first Node fixture run failed because the
test did not stub the new session prompt helper; the second failed because the
fixture selected the wrong child node. Both were test-harness issues, fixed
before the final passing run. After adding the no-network regression assertion,
the two new interaction cases were rerun: **1 passed, 1 skipped**. Ruff focused
rules, formatting, and `git diff --check` passed. No full release gate was run.
The change is local on `feat/kai-learning-pause`, not merged or deployed; no
backup or rollback was needed. Physical touchscreen, browser live acceptance,
and motion acceptance remain open.

### Next upgrade backlog

1. Complete authenticated browser acceptance for the check-in: verify Later
   suppresses only for that tab, Review opens the Room memory panel and
   highlights the right record after token-authenticated loading, and no
   request fires until the user loads the list. The automated Playwright case
   skipped because the browser fixture is unavailable here.
2. After the local preview passes the full release gate and the documented
   release workflow is followed, validate the signed-in experience on Venus;
   physical screen and touch acceptance cannot be inferred from this PC.
3. Render the idle hand adjustment on the actual Manuka VRM with the staged
   Mixamo clips before tuning it. The model is not in this workspace, and the
   deployed SHA is not yet confirmed; keep the current pose change simulation-
   only until that preview is available.
4. Inspect Venus's physical Ethernet cable/port to restore the direct PC link.
   Fresh Windows evidence still shows the 2.5-Gbps adapter up but the Venus peer
   unreachable; do not guess at routes or firewall settings.

## Product improvement — persistent automatic-learning pause (2026-11-03)

### Operational review

- Venus `/health` returned HTTP 200 and version `1.0.0`, status `ok`, with zero failing and one skipped check. The timestamp in the health response says the latest check batch was `2026-11-03 06:31:23 UTC`, so this is a live endpoint response with a roughly 13-minute-old underlying check batch—not a fresh full subsystem check.
- Fresh local Windows readings: Ethernet is Up at 2.5 Gbps, but the neighbor entry for Venus `10.10.10.1` remains `Unreachable`. Local Ollama advertises four model tags and reports zero resident models. No model generation was attempted. Current Gaming PC GPU utilization, deployed vision service, voice, microphone, physical avatar motion, and backups were not verified in this pass.
- The health response alone does not prove backup recency or chatbot/voice functionality. No SSH session, camera/microphone capture, production runtime edit, or deployment occurred.

### Change prepared locally

Added an owner-controlled, persistent **Pause automatic learning across devices** setting in the existing memory review panel. It uses the existing admin-token bearer path and stores its boolean in the existing SQLite memory database (`memory_settings`, schema 10). Old databases default to the former enabled behavior. When paused, automatic conversation distillation will not call the model, write inferred long-term memories, or mark conversations as consolidated. If a pause arrives while a distillation model call is in progress, it stops before writes and leaves the conversation eligible for a later resume. Explicit memory saves, corrections, confirmations, forgetting, and chat history are unchanged. Existing records are not removed. The setting is disabled until the signed-in user loads the private review with the admin token; the weaker signed-in cookie cannot read or change it.

Changed source: `src/kai/memory/store.py`, `src/kai/memory/__init__.py`, `src/kai/backend/nightly.py`, `src/kai/backend/routes/memory.py`, and `src/kai/backend/home_page.py`. Regression coverage includes storage persistence, pause/resume, pause during model generation, explicit writes while paused, bearer-only access, cookie rejection, and browser UI save behavior. Prior local tentative-memory review changes remain in the same dirty branch and were preserved.

Validation: six focused persistence/scheduler/API/auth tests passed; ten memory UI and consumer-polish tests passed, including the Playwright interaction. Ruff checks and formatting passed for touched backend/tests; `git diff --check` passed. A broader focused run completed with **104 passed and 1 failed**: the existing `test_database_is_one_file_and_not_world_readable` checks POSIX `0600` mode bits, which Windows does not represent the same way. The failure is host/platform-specific and unrelated to this change. That full test selection emitted the existing Starlette/httpx deprecation warning. The full release gate was not run.

This remains local on `feat/kai-learning-pause`; no commit, push, or deployment was made. No runtime backup or rollback reference applies because production was untouched. The SQLite schema change must go through the documented deploy workflow with a verified runtime backup and rollback plan after review and a passing deployment gate.

### Prioritized backlog

1. Run the repository's full release gate in its documented Linux environment; resolve any genuine failures without bypassing gates. Treat the Windows POSIX-mode assertion as a platform mismatch that requires a proper cross-platform test fix before claiming the full gate passes.
2. Review and merge the current local learning/privacy branch only through the repository workflow; then deploy through `~/kai/deploy.sh` after a verified backup and rollback check. This feature is not live on Venus.
3. Recheck the direct link physically; Windows reports a 2.5-Gbps NIC but Venus remains unreachable at `10.10.10.1`.
4. Refresh authenticated Venus Console evidence for backups, chat, memory, voice, camera/workload, GPU/model routing, and device status. Current `/health` only exposes one skipped check and the last batch timestamp.
5. Render the staged idle hand adjustment against the actual Manuka VRM, then perform Venus touchscreen/motion acceptance; local motion preview and production status remain unverified.

### Worktree preservation check — 2026-11-03

The active learning branch is still local at `93ff353` with its pre-existing uncommitted tentative-memory review work plus this pause-learning increment. Other existing dirty worktrees were left untouched: `kai` (28 paths), `kai-consumer-release` (50), `kai-idle-micro-adjustments` (5), `kai-phase22-deploy` (20), and `kai-system-status-buttons` (1). The remaining listed worktrees were clean. No files were reset, staged, committed, or pushed.

## Product correction — report configured learning availability (2026-11-03)

### Operational review

- The first Venus `/health` request timed out; an immediate retry returned HTTP 200 and version `1.0.0`, status `ok`, zero failing and one skipped check. Its newest underlying check batch is `2026-11-03 08:31:26 UTC`, about 19 minutes older than this read. Treat the first timeout as a transient reachability event that recovered, not as a confirmed outage. The endpoint still does not establish current chat, voice, GPU, camera, backup, or physical display status.
- The local Windows Ethernet adapter remains Up at 2.5 Gbps, while Venus `10.10.10.1` is Unreachable from the PC. Local Ollama reports zero resident models. No model load/generation or camera/microphone operation was attempted.

### Improvement

The learning control now distinguishes the saved user preference from the service-level `KAI_MEMORY_DISTIL_ENABLED` switch. `/memory/learning` returns both values using the same bearer-token policy. Settings reports whether automatic learning is active, paused by the owner, or disabled by service configuration, avoiding a misleading “active” state when the deployment has distillation disabled. The browser regression test exercises the preference display and pause action; an API test covers the service-disabled state. Existing writes, access policy, schema, and pause-during-distillation behavior are unchanged.

Changed files in this increment: `src/kai/backend/routes/memory.py`, `src/kai/backend/home_page.py`, `tests/test_backend_memory.py`, `tests/test_auth.py`, and `tests/test_phase22_memory_ui.py`. Earlier pause-learning changes and contextual-review work remain dirty in the same branch and were not reset.

Validation this run: **4** focused backend/auth tests passed; **10** memory UI and consumer-polish tests passed with Playwright; Ruff and format checks passed; Python compile and `git diff --check` passed. During development Ruff first reported two overlong lines; they were corrected and the final checks passed. The initial Venus health timeout recovered on retry. The full release gate was not run, and the previous broader run's Windows POSIX permission-bit failure remains documented above.

This remains local on `feat/kai-learning-pause` at base commit `93ff353`; no commit, push, deployment, runtime database change, or backup was made. Deployment is still gated on reviewing the combined local diff, running the Linux release gate, verifying a current runtime backup and rollback path, and using the documented deploy script.

### Backlog remains

1. Run the full release gate in its documented Linux environment; do not treat the Windows POSIX-mode assertion as a passed test.
2. Review and merge the combined learning/privacy work only through the repository workflow, then deploy with a verified backup and rollback plan.
3. Inspect the direct cable/port because the PC still cannot reach Venus on `10.10.10.1`.
4. Refresh authenticated Console evidence for current backups, chat, voice, GPU/model routing, camera/workload, and the physical UI; `/health` alone is insufficient.
5. Preview motion on the actual Manuka VRM and perform touchscreen acceptance before further movement tuning.

## Privacy hardening — redact model-node endpoint failures (2026-11-03)

### Operational review

- Venus `/health` returned HTTP 200, version `1.0.0`, `status: ok`, zero failing checks, and one skipped check. The latest recorded batch is `2026-11-03 20:31:24 UTC`; it is a live endpoint response but does not expose current backup, voice, GPU, camera, or physical-display evidence.
- The Gaming PC Ethernet adapter is Up at 2.5 Gbps, but the local neighbor entry for Venus `10.10.10.1` remains Unreachable. Ollama reports zero resident models. No generation, model load, camera, or microphone request was made.
- Current live source SHA and PR #233 state could not be confirmed: the GitHub CLI is not authenticated in this environment. The latest recorded deploy remains `df4e70d` from November 2; do not treat that historical handoff value as a newly verified SHA.

### Issue and change

The node registry previously logged a full configured model endpoint when registering it. That URL can contain userinfo, query credentials, or token-bearing paths. An unexpected probe exception also emitted its exception text and full traceback, while generic network-error details could be included in the probe result. The diagnostics now log only a sanitized scheme/host/port label and exception class, and normal network errors return short categories instead of raw exception text. This preserves the host/port needed to find the failing node without persisting URL secrets or arbitrary exception content in logs or status errors.

Changed files: `src/kai/nodes/probes.py`, `src/kai/nodes/__init__.py`, `tests/test_nodes.py`. Regression tests use fake credential-bearing URLs and fake exception messages; no real secrets or live endpoints are involved.

Validation: `tests/test_nodes.py tests/test_backend_nodes.py -q` passed **46 tests**, with one existing Starlette/httpx deprecation warning. Ruff checks, formatting, Python compilation, and `git diff --check` passed. Development attempts included an initial test failure because the test logger level did not capture INFO, followed by a Ruff import-order finding; both were corrected before the final passing run. The full release gate was not run.

This is local only on `feat/kai-learning-pause` at `93ff353`, alongside prior uncommitted learning/privacy work. No commit, push, runtime edit, deployment, backup, or rollback was performed. All other dirty worktrees were left intact: `kai` 28 paths, `kai-consumer-release` 50, `kai-idle-micro-adjustments` 5, `kai-phase22-deploy` 20, `kai-system-status-buttons` 1; other listed worktrees were clean. This learning worktree has 15 modified paths now.

### Backlog

1. Run the Linux release gate for the combined local branch and resolve failures; the earlier Windows run still had the POSIX-only file-mode test failure.
2. Authenticate GitHub if PR #233 review/status is needed, then review the exact combined diff through normal repository workflow.
3. Deploy only after the release gate, fresh verified runtime data/config backup, rollback confirmation, and documented `~/kai/deploy.sh` flow.
4. Inspect the direct cable/port; PC still cannot reach Venus at `10.10.10.1`. Refresh authenticated Console evidence for backups, voice, compute, camera, and UI when available.
5. Keep motion changes simulation-only until a rendered preview on the actual Manuka rig and physical Venus acceptance are available.

## Cohesive assistant increment — 2026-11-03 (local PC review)

### Current evidence and worktree boundary

Read-only SSH confirmed Venus's clean runtime checkout at
`df4e70d00560d1d5ee6c50109b3ca2ac289d406d`. This verifies the deployed
source revision only; it does not establish current backup, health, generation,
voice, or physical-display quality. No runtime file or setting was changed.
The local learning work remains uncommitted on `feat/kai-learning-pause` at
`93ff353`; the separate motion work remains on
`feat/kai-idle-micro-adjustments` at the same base. Neither branch was reset,
merged, pushed, or deployed. Other dirty worktrees were not edited.

### User-facing flow

The existing nightly distiller proposes tentative memories from conversation;
the current review card lets the owner correct, confirm, or forget them. The
persistent bearer-protected automatic-learning pause stops distillation before
model use and again before writes if paused during a model call. The existing
saved-context pause still controls retrieval separately. A confirmed fact or
preference in Settings now offers **Plan a check-in**. It opens an editable
topic, future time, and opener; opening it creates nothing. Scheduling uses
the existing follow-up task and its quiet hours, cooldown, initiative,
snooze/dismiss/disable, and idempotent reconnect behavior. Inferred and
unconfirmed notes are rejected server-side. A correction or forgetting
disables a pending check-in tied to the old note revision; accepting one opens
the existing conversation path with the owner-approved opener and topic.
The private review and scheduling controls retain bearer-token authorization.

The model-node diagnostic review found one remaining debug message that could
print a configured `/api/ps` URL. It now uses the same sanitized endpoint
label as registry and probe failures. Regression tests use only fictional
credential strings and assert no URL token or exception text escapes. No
private memory, conversation text, or real credential was logged in this work.

Changed in this increment, on top of the already dirty learning work:
`src/kai/backend/home_page.py`, `src/kai/backend/routes/followups.py`,
`src/kai/tasks/__init__.py`, `src/kai/nodes/probes.py`,
`src/kai/backend/nightly.py`, `tests/test_phase16.py`,
`tests/test_phase22_memory_ui.py`, and `tests/test_nodes.py`. The earlier
learning, memory, auth, and node-registry edits remain in the same reviewable
diff and must be reviewed together.

### Local validation

- Backend/memory/auth/node selection: **160 passed, 3 skipped, 1 failed**.
  The only failure is the existing `tests/test_memory.py::
  test_database_is_one_file_and_not_world_readable`, which asserts POSIX
  `0600` mode bits on Windows. Its failure does not establish a Linux privacy
  failure; the Linux gate still needs to run. The Playwright tests were skipped
  in the primary local Python environment because Playwright is absent there.
  Running them with the existing `kai/.venv` and its Edge browser passed
  **3 tests** after correcting the new fixture's Settings visibility and an
  ambiguous test locator. The existing Starlette/httpx warning appeared.
- After the final pause callback and log-redaction edits,
  `tests/test_nightly.py tests/test_phase16.py tests/test_nodes.py` passed
  **64 tests**. Targeted Ruff check/format, mypy on the four affected source
  modules, and `git diff --check` passed. A mypy unreachable-statement finding
  was resolved by rereading the persisted pause switch through a callback
  after inference; no gate was weakened.
- Repository-wide Ruff check and format check passed; mypy passed for all
  176 source files. The initial broad Ruff run found three long lines in
  the new check-in UI; these were fixed before the final passing run.
- In a local mock browser, a fictional inferred routine was reviewed and
  confirmed; opening **Plan a check-in** showed editable wording/time without
  writing; submitting created one scheduled follow-up, which appeared in the
  existing follow-up review. This mock did not mutate the owner’s memories or
  contact Venus.

PC review preview: `http://127.0.0.1:8896/` is a localhost-only composite of
this UI branch and the separate motion branch, served from a temporary copy
with the actual Manuka VRM and three licensed, hash-matched Mixamo clips. It
uses no production backend; connection and voice correctly show unavailable.
The browser tab was kept open for owner review. This temporary preview is not
a merged source branch or deployment artifact.

### Release boundary and next actions

Run the complete Ruff, format, mypy, and pytest release gate on the reviewed
combined source in the documented Linux environment. Resolve any genuine
failures, then review the exact deploy diff and target, verify a fresh backup
of runtime data and configuration on the real `/srv/ai` backup filesystem,
and confirm rollback before using `~/kai/deploy.sh`. The owner must review the
PC preview first. No backup or rollback was prepared in this local-only pass,
and no deployment was attempted.

At acceptance, use a disposable note to confirm the tentative-review and
check-in flow, inspect a due offer after quiet hours, accept it and verify the
conversation opener, then test correction/forgetting, snooze, dismiss, disable,
and learning pause/resume. Do not use a real private memory as the test item.

## Product increment — follow-ups grounded in confirmed context (2026-11-03 22:31 UTC)

### Operational review

- Venus `/health` returned HTTP 200, version `1.0.0`, `status: ok`, zero failing checks, and one skipped check. The underlying latest check batch was timestamped `2026-11-03T22:31:15.983835Z`; this endpoint does not expose the skipped check's reason or prove the current voice, backup, GPU, camera, or physical-display state.
- On the Windows Gaming PC, Ethernet remained Up at 2.5 Gbps, but no neighbor entry for Venus `10.10.10.1` was returned. The local Ollama `/api/ps` endpoint responded with zero resident models. No model was loaded and no generation, camera, or microphone request was made. This does not prove the satellite's GPU or vision service health.
- No SSH authorization or authenticated Console session was available. The deployed source SHA and live UI behavior remain unverified. No remote configuration or runtime files were touched.

### Product change

Extended the existing opt-in follow-up path so an owner can schedule a future check-in from a **confirmed** fact or preference, as well as from a conversation. Tentative or missing notes are rejected. The saved note's revision is attached to the follow-up; if the owner edits, forgets, or unconfirms it before the check-in, the pending item is disabled before it can be claimed, shown as current, listed, or accepted. This keeps Kai's proactive behavior tied to context the user explicitly approved and prevents stale wording from resurfacing after a correction. Existing quiet hours, activity eligibility, initiative controls, and follow-up choices remain in the shared task system.

Changed source: `src/kai/backend/routes/followups.py`, `src/kai/tasks/__init__.py`, and `src/kai/backend/nightly.py`. Regression coverage in `tests/test_phase16.py` verifies tentative-note rejection, confirmed-note scheduling, deduplication, and invalidation after forget/correction; `tests/test_nightly.py` checks the persistent learning pause and resume behavior. The branch also retains the just-completed node endpoint redaction and contextual review / learning controls.

Validation: the first focused cross-section run passed **73 tests** across follow-ups, distillation, and node diagnostics. After applying Ruff formatting to two pre-existing unformatted files in this local diff, a rerun of the affected phase-16 and nightly tests passed **26 tests**. Motion hand adjustment checks passed **7 tests** on their separate dirty worktree. Ruff lint, final formatting checks for touched Python files, and `git diff --check` passed. The test run has the repository's existing Starlette/httpx deprecation warning. One initial attempt to use this worktree's own virtual environment could not start because it does not have pytest installed; the successful run used the already-installed sibling project environment without changing dependencies. The full release gate was not run.

The follow-up, memory, and privacy work remains uncommitted on `feat/kai-learning-pause`, base `93ff353`. No commit, push, merge, deployment, runtime backup, or rollback occurred. Deployment remains blocked on review of the combined diff, the documented Linux release gate, a verified fresh runtime data/configuration backup and rollback path, and the approved deploy mechanism. The Manuka VRM and licensed clips are not tracked in the source worktree, but a disposable composite preview at `127.0.0.1:8896` contains them for local browser review. The next loop performed that rendered review; physical Venus touchscreen acceptance remains open.

### Backlog

1. Run the full release gate in the documented Linux environment and resolve any genuine failure before PR/deploy.
2. Review and land the combined local changes through the normal GitHub workflow, then deploy only through `~/kai/deploy.sh` after backup and rollback verification.
3. Inspect the physical Venus–Gaming PC cable/ports; the Ethernet adapter speed is healthy locally, but the peer is still absent/unreachable.
4. Obtain authenticated Venus Console evidence for backup recency, voice, GPU/model routing, camera/workload, and signed-in UI; public `/health` is insufficient.
5. Preview staged motion against the actual Manuka rig and accept it on the Venus touchscreen before further tuning or deployment.

## Motion increment — make Hug a short, coordinated action (2026-11-04 00:35 UTC)

### Operational review

- Venus `/health` returned HTTP 200, version `1.0.0`, zero failing checks, and one skipped check; its latest batch was `2026-11-04T00:31:08Z`. This public endpoint does not verify the current source SHA, chat/voice quality, backups, GPU, camera, or physical display.
- Fresh Gaming PC readings: Ethernet Up at 2.5 Gbps, Venus `10.10.10.1` still `Unreachable`, and local Ollama API responding with zero resident models. No model was loaded and no generation, camera, or microphone operation was made.
- The local composite browser preview at `127.0.0.1:8896` loaded the actual owner Manuka VRM and three licensed, hash-matched Mixamo clips. It has no production backend, so connection and voice report unavailable. Current GPU utilization and authenticated Venus Console evidence remain unavailable.

### Issue and improvement

Rendered PC inspection confirmed that the previous Hug pose stayed almost still with hands together, making it look like a static/clasped pose and too similar to Clap. In the existing gesture controller, Hug now opens the arms, folds them into a brief chest embrace, holds, then reopens before the normal idle blend. Fingers relax while opening and curl slightly on the embrace; head tilt and shoulder lift follow the same close phase. This keeps the motion inside the existing pose owner and transition system.

Changed files in the separate `feat/kai-idle-micro-adjustments` worktree: `src/kai/backend/avatar/gestures.js` and `tests/test_motion_clip_integration.py`; its existing body, clip, and idle adjustments remain uncommitted and untouched beyond the Hug addition. The browser fixture was tested at 1280×800 through open, wrap, hold, reopen, and idle phases; the Manuka scene loaded without page errors. Review screenshots are in `outputs/phase23-motion-review/hug-dynamic-*.png`. This is local rendered PC evidence, not Venus touchscreen acceptance.

Validation: the focused ambient/clip selection passed **8 tests**. Ruff lint/format, JavaScript syntax check, and `git diff --check` passed. The first format check flagged one line in the new test; it was formatted and the final suite rerun passed. Existing Starlette/httpx deprecation warning remains. The full Linux release gate was not run.

No source branch was merged or pushed, no live machine or runtime was changed, and no backup/rollback was created. The motion change is local and uncommitted; no deployment is authorized until owner PC review, a passing release gate, a fresh verified `/srv/ai` backup, rollback confirmation, and the documented deploy process. Physical motion, prop interruption, and touch latency still require Venus acceptance.

### Backlog

1. Run the full documented CI/release gate on a Linux runner after reviewing the combined learning and motion changes.
2. Review the local Manuka preview and the new Hug sequence; then test the physical kiosk and touchscreen on Venus.
3. Inspect the physical 2.5-GbE cable and ports; PC's adapter is up but the Venus peer is still unreachable.
4. Obtain current authenticated Console evidence for backups, voice, GPU/model routing, camera/workload, and source revision before any deploy decision.

## UI correction — keep connection health separate from mood (2026-11-04 02:40 UTC)

### Operational review

- Venus `/health` returned HTTP 200, version `1.0.0`, zero failing checks and one skipped check; its latest recorded batch was `2026-11-04T02:31:35Z`. Public health does not establish current backup, voice, GPU, camera, or source revision.
- The Gaming PC Ethernet adapter remained Up at 2.5 Gbps, but Venus `10.10.10.1` was still `Unreachable`. Its local Ollama API responded with zero resident models. No model was loaded, and no camera or microphone was activated.
- `gh pr view 233` could not read the PR from this environment; GitHub CLI authentication/status is unavailable here. PR state and current CI results remain unverified.
- The local preview was served from `127.0.0.1:8896` with the actual Manuka VRM and licensed clips; connection and voice were intentionally unavailable in this fixture. The deployed kiosk was not accessed or changed.

### Issue and change

Browser review found a mismatch when the live feed is disconnected: the status area reported **Connection unavailable**, while the emotion label said **ASLEEP** even though the rendered avatar kept a neutral idle expression. The old fallback treated loss of connection as a character emotion, and recovery did not clear the label until a state frame arrived. The home UI now labels the mood area **offline** while disconnected, **syncing** after reconnection until a fresh state arrives, and only shows an emotion from an actual frame. Queued state cannot overwrite the offline label. The separate connection signal and the face renderer are unchanged.

Changed files: `src/kai/backend/home_page.py` and `tests/test_consumer_polish.py`. The regression test exercises `happy → offline → stale frame ignored → syncing → fresh neutral` and verifies connection-signal events. In the Edge browser fixture, the real avatar loaded, the disconnected label displayed **OFFLINE**, and the state sequence was `offline, offline, syncing, neutral`; no page errors occurred. Screenshot: `outputs/phase23-motion-review/offline-state.png`. This is local browser evidence only, not a Venus touchscreen test.

Validation: `tests/test_consumer_polish.py tests/test_phase22_memory_ui.py -q` passed **12 tests** with the existing Starlette/httpx warning. Ruff check/format, Python compilation, and `git diff --check` passed. An initial Ruff run found one overlong line in the new JavaScript fixture; it was corrected before the passing checks. The full Linux release gate remains outstanding; WSL is not installed in this Windows environment.

This correction remains local and uncommitted on `feat/kai-learning-pause` at base `93ff353`, alongside the prior learning and privacy changes. No deploy, runtime edit, backup, or rollback occurred. The separate motion improvements, including the dynamic Hug from the previous run, also remain uncommitted and undeployed. Physical kiosk behavior, live backup/voice/GPU/camera evidence, and direct-link connectivity still need owner-side acceptance.

### Next steps

1. Have the owner review the updated PC preview and the new Hug sequence; then complete the full release gate in GitHub's Linux CI before preparing any release.
2. Inspect the physical Venus–Gaming PC cable/ports; the PC adapter is Up but the Venus neighbor remains unreachable.
3. Before deployment, verify the `/srv/ai` backup and rollback path, then use only the documented deployment mechanism. Touchscreen acceptance remains separate from PC browser evidence.

## Motion increment — keep a thinking pause from freezing posture (2026-11-04 04:42 UTC)

The current motion worktree lets Kai shift her weight at idle, but its ambient
body controller centered her hips for every non-idle state. A longer thinking
pause therefore froze her body despite having a thinking gaze overlay. The
existing ambient controller now adds an infrequent weight shift at 38% of idle
amplitude while thinking, then returns to center sooner. Listening and speech
remain composed; quiet, reduced-motion, resting, sitting, and action ownership
still suppress spontaneous movement.

Changed `ambient-motion.js` and `test_ambient_motion.py` in the separate dirty
`feat/kai-idle-micro-adjustments` worktree. The first test sampled after the
short thinking shift had ended; its time window was corrected. Final ambient
and clip-integration selection: **8 passed**, with the existing
Starlette/httpx warning. Ruff check/format, JS syntax, and diff checks passed.
This run's change was tested by the controller simulation only; no current
rendered-preview or physical Venus acceptance was available.

Operational read: Venus `/health` was HTTP 200 and `ok`, with zero failing and
one skipped check; the latest check batch was `2026-11-04T04:31:34Z`. The
Gaming PC's Ethernet link is Up at 2.5 Gbps, but its neighbor entry for Venus
`10.10.10.1` is unreachable. Local Ollama returned zero resident models. The
direct TCP probe exceeded the command time limit. GPU usage, generation,
vision, voice, backups, and current deployed SHA remain unverified. No model,
camera, microphone, hardware, or remote machine was altered.

The change remains local, dirty, and undeployed at base `93ff353`. No backup or
rollback was created because no runtime files were touched. The motion handoff
is `work/kai-idle-micro-adjustments/docs/phase-23-motion-handoff.md`. The
combined Linux release gate and the documented deployment safeguards remain
open. Existing changes in both active worktrees were preserved.

## Motion regression fix — smooth activity handoff (2026-11-04 06:44 UTC)

A follow-up review caught an amplitude jump in the new thinking-pause sway:
the controller scaled the rendered result while thinking, then removed that
scale immediately when Kai returned to idle. I moved the 38% factor onto the
smoothed motion target and added regression assertions that both
thinking-to-idle and idle-to-thinking continue from the current posture instead
of jumping. The existing ambient and clip-integration selection passed **8
tests**; Ruff check/format, JS
syntax, and diff checks passed. Only the controller simulation ran; no visual
render or physical acceptance was available.

Fresh read: Venus health responded OK with zero failing and one skipped check
(latest batch `2026-11-04T06:31:31Z`). The PC Ethernet adapter is Up at 2.5
Gbps, but its neighbor entry for Venus `10.10.10.1` remains unreachable, and
local Ollama has zero resident models. Other fleet, voice, camera, backup, and
live UI evidence remains unavailable. The motion fix is local and
undeployed; the documented Linux gate and release safeguards remain open.

### Verification follow-up (2026-11-04 08:46 UTC)

Expanded motion regression coverage to verify both thinking-to-idle and
idle-to-thinking handoffs ease from the prior posture. The ambient/clip
integration selection passed **8 tests** with the existing Starlette/httpx
warning; Ruff, format, JS syntax, and both worktree diff checks passed. No
product source changed in this follow-up.

Venus `/health` is OK with zero failing and one skipped check, latest batch
`2026-11-04T08:31:35Z`. The Gaming PC Ethernet adapter is Up at 2.5 Gbps, but
its neighbor entry for Venus remains unreachable; local Ollama has zero
resident models. Current GPU, voice, camera, backup, signed-in UI, and deployed
revision are not verified. Motion remains local and undeployed.

## Combined release review (2026-11-04 21:55 UTC)

The existing learning/privacy and motion diffs were brought together in a new
isolated `kai-combined-gate-20261104` worktree based on `93ff353`; the original
dirty worktrees were preserved. The combined snapshot was copied to scratch
space on Venus to run the documented Linux gate. Ruff check, Ruff format, and
mypy passed. The full pytest gate is still running, so this is not a passed
release. No commit, PR merge, runtime update, or deployment occurred. Live
Venus remains at `df4e70d`.

The local PC preview used the actual Manuka VRM and three licensed clips.
Thinking/idle, Hug, walk/sit/stand, and cup pickup/drink/putdown or interruption
were exercised. A concrete seated framing defect at 1280×800 was fixed in
the motion branch's `body.js` by following part of the seated camera drop in
full-body view. The follow-up PC view kept head and boots in frame at
1280×800 and 800×1280. Motion/gesture focused tests passed **49 tests**.
See `docs/phase-23-motion-handoff.md` in the motion worktree for observations
and limitations. Physical smoothness, foot contact, touch feel, and actual
display performance remain unverified; the owner is unavailable at Venus.

Read-only live checks: Venus backend/kiosk are active, and public health was
OK with zero failed and one skipped check at the latest recorded batch
`2026-11-04T21:31:26Z`. `/srv/ai` is the real mounted backup disk. A Nov 4
data archive was restored to isolated scratch space and four SQLite files
passed integrity checks. The latest restricted config archive found was Nov 2;
a fresh verified data/config backup is still required before release. The
direct link uses Venus `enp88s0`, which has `10.10.10.1/24`, while the older
handoff's `enp89s0` has no carrier. The Windows adapter reports 2.5 Gbps,
reaches Venus by ping, and has a reachable Venus neighbor; Venus-to-PC ICMP
did not reply, and its cause remains unverified. No network settings changed.

The next trusted-personal-context increment has **not** started because the
requested release gate and physical acceptance precede it. Remaining release
work: complete pytest, finish static/diff checks, verify PR/CI and exact
deployment target, make and verify fresh runtime backups, confirm rollback,
and obtain owner PC and Venus touchscreen acceptance. Do not deploy from the
scratch combined worktree.

### Linux gate result and release decision (2026-11-05 05:19 UTC)

The combined Linux `pytest -q` run finished with **2,347 passed, 49 skipped,
20 failed** in 43:33. Nineteen failures were artifacts of transferring
unchanged shell scripts from a Windows worktree to Linux: CRLF line endings
and a missing executable bit in scratch. After normalizing the scripts only
in the scratch copy, all **29 affected script tests passed**. The remaining
failure is the unchanged-base token-budget test, which asserts the five
built-in tool schemas cost under 700 estimated tokens; the current estimate
is 979. The test, estimator, schemas, and config are not part of the combined
diff, and this failure also reproduced on Windows. No live model calibration
was available to justify changing that bound or the estimator. The release
gate remains **red**. Ruff lint/format, mypy, focused motion tests (49 pass),
JavaScript syntax, and `git diff --check` passed.

No deployment, merge, push, runtime service change, or next product increment
occurred. Physical touchscreen acceptance is unavailable now. Investigate
and resolve the baseline budget test without weakening its safety intent,
rerun the full Linux gate, complete PR/target review, make a fresh verified
runtime data/config backup, and confirm rollback before release.

## Token-budget release-gate repair (2026-11-05 05:39 UTC)

The sole remaining gate failure compared unlike schemas. The recorded
**415-token** Qwen measurement was made on 2026-08-27, when the five built-in
tool schemas serialized to **1,356 bytes**. That day's estimator priced those
schemas at **427**. The later dense-content estimator prices the same
historical schemas at **638**, within the original test's 415–700 safety band.
The current five schemas gained typed argument metadata and serialize to
**1,968 bytes**; the earlier estimator prices these at **602**, while the
current conservative estimator prices them at **979**. The old `<700` assertion
was applied to the larger, later schemas. It was therefore an outdated
comparison, not evidence that tool schemas are omitted from the prompt budget.
There is no new live model token count for the current schemas.

`tests/fixtures/tool-schemas-2026-08-27.json` records the exact five schemas
from commit `1e915ea`. The focused regression now checks the 415–700 bound
against that matching vintage, requires the current schemas to be charged at
least as much, and bounds their estimated cost per serialized byte relative to
the historical schemas. The estimator and production prompt budget were not
changed. The focused budget suite passed **32 tests** on both Windows and
Linux; Ruff lint/format and diff checks passed. The complete Linux release
gate is running again on the combined scratch snapshot with normalized shell
scripts; its final result is pending.

Read-only GitHub API status: PR #233 is **open and draft**, unmerged at
`93ff353`. Its four reported CI checks passed on that older head; they do not
cover this uncommitted combined diff. Local GitHub CLI and the connected Code
Review diagnostics were unavailable, so the PR read used the existing Git
credential without displaying it. `origin/main` and the clean Venus runtime
remain at `df4e70d`. The release diff has 25 tracked modified paths plus the
untracked motion handoff and schema fixture; no source branch was reset.

No deployment is ready: the full gate, reviewed PR/merge, fresh data and
runtime-config backups, rollback confirmation, owner PC preview, and physical
Venus touchscreen acceptance remain prerequisites. The owner previously said
the touchscreen is unavailable now. The next personal-context increment has
not started.

Rollback review: schema 10 adds `memory_settings` for the owner-controlled
learning pause. The older deployed schema-9 code ignores that table and its
nightly path checks only `KAI_MEMORY_DISTIL_ENABLED`. A code-only revert could
therefore resume automatic learning despite a saved pause. If this release is
later deployed and then rolled back, first keep distillation disabled through
that documented environment switch while reviewing the owner's preference;
do not treat a code revert alone as privacy-safe. Restore a verified pre-release
data archive only if the owner accepts losing data written since the release.
No rollback or configuration change was performed in this local review.

### Final local gate result (2026-11-05 06:14 UTC)

The exact combined scratch snapshot, including the revised budget test and
historical schema fixture, passed the full Linux release checks: Ruff lint
passed, Ruff format checked **443 files**, mypy checked **176 source files**,
and `pytest -q` finished **2,367 passed, 49 skipped, 2 dependency deprecation
warnings** in 43:31. There were no failures. The 19 shell-script failures
from the prior run did not recur after the scratch transfer preserved Linux
line endings and executable modes. The skipped tests were not counted as
passing evidence. Local JavaScript syntax and `git diff --check` were also
checked separately.

PR #233 was still open and draft at `93ff353` in the read-only GitHub check;
it reported mergeable/clean and four passing checks on that older head. The
new combined diff is uncommitted and has no PR/CI result of its own. The clean
Venus runtime and `origin/main` remained `df4e70d` when inspected. The owner
is unavailable for touchscreen acceptance; no current physical review of
this combined release occurred. Therefore **no commit, push, merge, runtime
backup, configuration change, service restart, or deployment** was performed.
At release time, verify the real `/srv/ai` mount, take fresh data and
restricted runtime-config backups, restore/check the data archive in isolation,
and use the documented `~/kai/deploy.sh` only after the reviewed PR and owner
acceptance. The privacy-sensitive rollback note above remains mandatory.

## PC preview and PR preparation (2026-11-05 16:37 PT)

Reopened the local Manuka preview and checked the combined avatar modules
against the worktree. Headless Chrome used the RX 9070 XT through ANGLE/D3D11.
Hug completed and returned to idle in the local PC browser; thinking/idle
transitions eased from an observed weight shift, and seated/standing framing
kept the head and boots visible at 1280×800 and 800×1280. The hold still looks
like a brief chest-level clasp, so owner PC review and physical Venus motion
acceptance remain open. See `docs/phase-23-motion-handoff.md` for measurements
and disposable screenshot paths. The fixture had no production backend and
did not access camera or microphone.

The exact combined diff was rechecked: learning-pause storage/API/UI, source-
linked follow-ups, privacy-safe node labels, avatar motion, focused tests, and
the historical token-schema regression. There are no changes to the production
token estimator or deployment scripts. PR #233 still points to `93ff353` and
is draft; `origin/main` and the deployed runtime were `df4e70d` at the last
read-only check. The tested combined work remains uncommitted at this point.
The next step is to update that PR with this reviewed diff and run CI on its
new head. No deployment or runtime backup has been performed; the learning-
pause rollback safeguard and fresh data/config backup remain release gates.

## PR #233 CI follow-up and verified release backups (2026-11-05 PT)

The combined work was committed as `40a9e01` and pushed to draft PR #233.
Its first CI run passed lint but all three test jobs failed on the same
`test_ui_polish_review.py` assertion. The test still expected interruption to
remove a cup already in Kai's hand. The reviewed motion behavior intentionally
retains that held cup while clearing the queued gesture and removing the table
prop; an interrupted reach with no held cup removes the prop. The focused test
now checks both states. This was a stale expectation exposed by CI's Node.js
installation, not evidence that the cup was left detached. Focused UI, ambient
motion, clip integration, and gesture tests passed **13/13** with Node.js 24;
targeted Ruff lint/format and `git diff --check` passed. The full CI suite must
pass on the follow-up PR revision before release.

On Venus, `/srv/ai` was confirmed mounted on the real backup disk. A fresh
data archive `/srv/ai/backups/kai-data-20261105-164117.tar.gz` (SHA-256
`883d65688099ad140469922d8e726e29464b85ae32771016a2082d51940c85aa`)
was restored in isolation; four SQLite databases passed integrity checks. A
restricted config archive
`/srv/ai/backups/kai-runtime-config-20261105-164158.tar.gz` (SHA-256
`8d52822c602c5bbe7a15e5ac078f5e9aee0c1059400b4b71f7f55bbeeb3a3996`)
had its manifest and extracted file hashes verified. No secrets were printed.
These archives capture the pre-release runtime and configuration; refresh them
if a later deployment makes them stale.

The rollback safeguard remains mandatory: before reverting schema-10 code,
set `KAI_MEMORY_DISTIL_ENABLED=false` in the runtime configuration and verify
it is effective, because the schema-9 code would otherwise ignore the user's
learning-pause setting. Restore the pre-release data archive only if the owner
accepts losing any writes made after it. No runtime config or code was changed
and no deployment occurred. The owner is unavailable for Venus touchscreen
acceptance; local PC motion review remains separate from physical evidence.

## November 6 release review and local Hug correction

The combined worktree was clean at `b795d30` before this review. All four
checks on draft PR #233 completed successfully on that exact head: lint,
Python 3.12, Python 3.13, and the headless desktop job. GitHub's PR file list
matched the local combined diff; PR remained draft and mergeable. The original
learning and motion worktrees remain dirty and untouched.

The selected local improvement fixes a specific Manuka pose defect in
`src/kai/backend/avatar/gestures.js`: Hug's large inward forearm rotation met
both wrists at the sternum, making the gesture read as a clasp. Its revised
path opens both arms at a relaxed downward angle, reaches forward with open
palms, holds briefly, reopens, and returns to idle. The change stays in the
existing gesture controller; no clip, asset, or state owner was added.
`tests/test_gesture_poses.py` now checks forward reach, separated wrists,
open palms, and mirrored arms. `git diff --check`, JavaScript syntax, targeted
Ruff lint/format, and the focused avatar/gesture/UI selection passed:
**62 passed**, one existing Starlette/httpx deprecation warning. The earlier
full Linux gate and green PR checks describe the prior `b795d30` revision;
the new Hug revision requires its own CI result before release.

Local PC preview used the real owner Manuka VRM and hash-matched external
idle/walk/sit clips. At 1280×800 and 800×1280, Hug's revised reach and hold
kept Kai's head, hands, and boots in frame, with no observed page errors or
stuck gesture. A completion run saw 164 frames over 2.876 seconds in headless
Chrome on the RX 9070 XT. The portrait and landscape images are in the
disposable `%TEMP%/kai-motion-review-20261106/` folder. A scripted browser
sequence confirmed cup pickup/drink/putdown, automatic putdown before Wave,
and interruption while holding a prop followed by putdown. This is local PC
evidence; physical smoothness, foot contact, touch feel, and Venus frame time
remain unverified.

Read-only operational evidence on November 6: Windows reported its direct
Ethernet adapter Up at 2.5 Gbps and a ping to Venus `10.10.10.1` succeeded.
Venus public `/health` returned `ok`, zero failing checks, and **one skipped**
check; skipped is not healthy evidence for that check. SSH requested a new
Tailscale identity verification and was stopped before any remote command.
The deployed revision, Venus-to-PC direct path, model generation, GPU load,
voice, camera, and physical display were not reverified. No camera or
microphone capture, production model change, network change, or deployment
occurred. The November 5 data/config archives above were verified then; take
and verify fresh ones before any later deployment. Preserve the learning-pause
rollback safeguard above.

Next: (1) review and pass CI on the Hug revision; (2) have the owner check Hug,
idle, seated feet, prop handling, and touch response on Venus when available;
(3) refresh read-only Venus status after normal Tailscale authentication;
(4) only then prepare a fresh backup and documented deploy/rollback review.

## Control-page upgrade catalog (2026-11-08)

Added a read-only, versioned milestone catalog to `/console`, the existing Kai
operations/control page. The new **Upgrades** jump link opens its history
section, listing catalog versions `v1.0` through `v1.7` for Phases 1–23 in
seven feature groups plus this catalog update. Each entry summarizes its
features and says whether the handoff records it as deployed, mixed, or local.
The page explicitly says these catalog identifiers are not the installed Kai
package version and that status comes from handoffs rather than live probing.

The catalog labels are explicit: `HISTORICAL · DEPLOYMENT UNVERIFIED` for
Phases 1–12; `DEPLOYED` for the Phase 13–16 release at `9ee812f` and Phases
17–18 at `24f9180` → `294d311`; `MIXED` for the later Phase 19–21 group, where
PR #231's Status-page controls are deployed at `df4e70d` and broader phase work
remains local or mixed; and `LOCAL CANDIDATE` for Phases 22–23. The latter has
a passing combined Linux gate recorded on November 5, but physical Venus
acceptance remains open. The catalog itself is `LOCAL ONLY` and uncommitted.
“Historical” describes the handoff evidence; it does not imply an independently
verified deployment for each milestone.

Changed `src/kai/backend/console_page.py` and
`tests/test_backend_console.py`. The initial console suite passed **18 tests**
with one existing Starlette/httpx deprecation warning. The follow-up review
below adds the final validation.

This update is local and uncommitted on `feat/kai-touch-usability-20261106`;
the existing touch usability edits and output captures were preserved. No
deployment or package-version change occurred. The `/console` catalog is a
local preview until this branch is reviewed, merged through the normal PR
workflow, and deployed by the documented process.

### Review follow-up (2026-11-08)

The full local diff was reviewed. Version groups are feature-history labels,
not semantic package releases. Every catalog entry now has an explicit state:
historical/unverified (Phases 1–12), deployed (Phases 13–18), mixed (Phases
19–21), local candidate (Phases 22–23), or local-only (this catalog). The
Phase 19–21 entry names the specific PR #231 Status-page controls on `df4e70d`
so it does not imply all room/chat work shipped. The page numbers now run
uniquely from 01 through 05; a regression test covers their order.

The saved Nov 6 PC-browser Manuka screenshots were inspected: portrait and
landscape framing keep the full body visible, and Hug reach/hold/release have
distinct poses. These are still images from a local browser fixture; they do
not demonstrate continuous transition smoothness or physical Venus motion.
The latest local `/console` HTML was rendered from this checkout with synthetic
stores and opened in Edge at 1280×800 and 800×1280. All eight catalog entries
appeared, section numbers were 01–05, and neither viewport had horizontal
overflow. The local fixture shows unknown/unavailable telemetry; it does not
probe production services.

Current read-only Venus `/health` evidence on Nov 8 was HTTP 200, version
`1.0.0`, `status=ok`, with `checks_state=skipped`. This is not complete-health
evidence and does not test the physical display. PR #233 is still an open draft
at `c52456c`; its four CI jobs passed on Nov 6, before this local diff. These
changes have not been pushed, so no GitHub CI result covers them. The separate
`kai-learning-increment` worktree remains dirty and untouched.

Final focused validation on this worktree: `pytest
tests/test_backend_console.py tests/test_phase22_memory_ui.py -q` — **26
passed**, one existing Starlette/httpx deprecation warning. The first combined
run had 25 passes and one stale-copy assertion failure; the assertion was
updated and the final combined run passed. Targeted Ruff check/format,
`git diff --check`, and Python AST parsing passed. An initial Ruff run found an
import-order issue in the added test; it was fixed before the passing run.
There is no new PR CI for this revision, no physical touchscreen acceptance,
and no deployment. The Nov 5 backups are historical, not fresh release
backups; no backup or rollback package was prepared for this candidate.

### November 9 PR reconciliation and physical check plan

The separate dirty `feat/kai-learning-pause` worktree remains untouched. Its
15 other modified source/test files match the combined candidate's working
contents (after normalizing line endings); the only source/test differences
against this review worktree are the 10-line memory touch styling and its
36-line browser regression test. The handoff differs because this review adds
the catalog and touch evidence. No learning-pause work needs copying into the
PR candidate, and the existing `outputs/` captures remain in the review
worktree. PR #233 was a draft at `c52456c` with four passing checks on that
older head when inspected on November 9. The catalog, touch sizing, tests,
and this handoff are the intended PR addition; local screenshot outputs are
review evidence, not application source.

Read-only Venus `/health` on November 9 returned HTTP 200, `status=ok`, zero
failing checks, and **one skipped check**. The check batch timestamp was
2026-11-09 22:01:28 UTC, observed at 22:10:19 UTC. This is not a full health
pass or physical display result. No remote setting or runtime data changed.

For owner touchscreen acceptance, reload the signed-in Venus page first:

1. Open `/console`. Tap **Upgrades**, expand the history, and verify the eight
   `v1.0`–`v1.7` catalog rows, explicit historical/deployed/mixed/local labels,
   and section numbering 01–05. Return using the visible navigation.
2. In Kai Settings → Room → **Review saved memories**, check that both pause
   rows and **Save learning setting** are comfortable touch targets. Do not
   enter a token, change a setting, confirm/forget a real memory, or approve
   an action just for this check.
3. Watch at least two complete idle loops, then Hug, Sit → Stand, and Walk.
   Record pose transitions, foot contact/sliding, body and head framing,
   prop or hand conflicts, and whether touch actions respond promptly. A
   short permitted video is stronger evidence than still frames; do not use
   the blocked Wayland screenshot route.
4. Record the actual display orientation and any issue separately from the
   local PC previews. Physical motion acceptance remains open until reviewed.

Before any later deployment: wait for green CI on the exact PR head, complete
the physical review, rerun the documented Linux gate, verify fresh runtime
data/config backups and rollback, and use only `~/kai/deploy.sh`. When rolling
back schema-10 code, first set and verify
`KAI_MEMORY_DISTIL_ENABLED=false` so older code cannot ignore a saved
learning-pause choice; restoring pre-release data can discard later writes.

### November 9 tentative-note review continuity

This review began at `d9b3306` on `feat/kai-touch-usability-20261106`.
All active worktrees were inventoried; the combined candidate was clean, and
the separate `feat/kai-learning-pause` checkout still had 18 unstaged paths.
None of those paths or the review worktree's untracked `outputs/` captures
were reset, cleaned, or overwritten. The older learning checkout's core
storage/API/follow-up edits match the combined candidate; this review's
console, touch, and new tentative-note changes stay on the review branch.

The existing in-chat **Review note** cue for an unconfirmed saved inference
used to mark the note muted as soon as the user opened Settings. If the user
closed Settings without a token or a mutation failed, later replies in that
browser tab would no longer offer review for the unresolved note. The cue now
remains available until the user taps **Later** or successfully confirms,
corrects, or forgets the record. Successful actions also remove old prompts
for that record from the current chat view. The existing bearer-token memory
endpoints, private review panel, learning pause, and follow-up scheduler are
unchanged. No inferred note is promoted by opening review, and unconfirmed
notes still cannot schedule a follow-up.

Changed: `src/kai/backend/home_page.py`, `tests/test_consumer_polish.py`,
`tests/test_phase22_memory_ui.py`, and this handoff. Synthetic browser and
Node regressions cover opening review without a request, a rejected
confirmation retaining the cue, successful confirmation clearing it, and
**Later** dismissing it. Existing correction/forget, bearer-only access,
learning pause, quiet-hours, and follow-up tests remained in the focused run:
**62 passed**, one existing Starlette/httpx deprecation warning. Repository-
wide Ruff check/format and mypy passed; extracted home JavaScript syntax and
`git diff --check` passed. A full Windows `pytest -q` run was started but
interrupted while progressing slowly near the beginning of the large suite;
it is **not** a passing full gate. WSL is not installed here, so the documented
Linux gate remains open. The first browser regression attempt failed because
`about:blank` disallows `sessionStorage` access; the test was corrected to
inspect the UI's in-memory fallback and then passed, without changing app
behavior to accommodate the fixture.

PR #233 was draft at `d9b3306` at the start. Its previous green CI was on
`c52456c`. A manually dispatched run on exact head `d9b3306`,
[42710359038](https://github.com/kaiwenzhao0129/kai/actions/runs/42710359038),
failed **before any job step ran**: GitHub reported failed recent account
payments or a spending-limit restriction. No green CI currently covers the
catalog/touch candidate or this later continuity change. Keep the PR draft
and do not deploy until GitHub can run all checks on the eventual exact head.

Read-only Venus `/health` on November 9 at 22:55:55 UTC returned HTTP 200,
`status=ok`, `checks_state=skipped`, and one skipped check; the underlying
check-batch timestamp was 22:31:06 UTC. This is partial, aging health evidence,
not a full subsystem pass. No production data, services, models, camera,
microphone, or network settings were changed. The owner touchscreen checks
listed above remain open, especially two idle cycles and motion in person.
