# Phase 22 — Trusted conversation context and memory controls

Local work on `feat/kai-character-action-clearance`, 2026-10-20. Nothing in this
phase was deployed, pushed, or verified on Venus or the Gaming PC. The existing
Phase 20 and Phase 21 local edits and user outputs were preserved. Prior
handoffs are historical evidence, not a claim about the current runtime.

## What changed

- `backend/context.py` keeps the current SQLite-backed selection: up to 20
  recent turns in the active conversation, relevant saved memories, confirmed
  standing preferences, topical excerpts, and recent conversation summaries
  only when asked to resume. Its prompt text now explicitly treats inferred
  items as tentative and generated summaries as paraphrases. It records the
  saved records supplied to the turn without creating another store.
- `routes/chat.py` and `schemas.py` include bounded saved-context metadata in
  ordinary replies, voice replies, and streamed `done` events. The home chat
  offers an expandable **Saved context available** cue showing the selected
  record's kind, origin, source and wording. This is an honest account of what
  the model *could* use; it does not claim to prove that the model used every
  item. No internal prompt is shown, and unrelated records are not added just
  to fill the cue.
- `home_page.py` adds **Settings → Room → Review saved memories**. The owner can
  inspect origin and evidence sources, correct a single record, forget it after
  confirmation, and explicitly download the JSON export. It reuses
  `GET /memory/export`, `PUT /memory/{id}`, and `DELETE /memory/{id}`. These
  endpoints remain bearer-token-only; the signed-in cookie's scope was not
  widened. The token stays in the page's password field while Settings is
  open, is cleared on close, and is never written to local/session storage.
  Failed reads clear stale cards rather than presenting them as current.
- The existing correction path promotes a correction to an explicit confirmed
  record and suppresses its former conversation source. Forgetting retains the
  existing source tombstone and knowledge-graph cleanup. No migration, new
  scheduler, remote configuration, or model placement change was made.

## Validation

The Phase 22 tests exercise topical versus unrelated memory selection,
inferred-origin labels, correction, forgetting, streamed metadata, missing
storage, and the bearer-token request boundary. A local Edge fixture exercises
review, correction, forgetting, and token clearing with mocked endpoints. The
existing same-day restore and explicit New chat tests remain part of the
focused run. Results on this worktree:

- Phase 22 context/UI, continuity, history, and streaming: **48 passed**.
- Backend memory and knowledge: **34 passed**.
- Phase 22 context plus existing context, memory confirmation, login, and
  home-history checks: **73 passed**. These groups overlap; do not add their
  counts as unique tests.
- `tests/test_conversation_memory.py`: **12 passed, 2 failed**. The two older
  expectations require an unrelated California fact and an unconfirmed
  preference to appear for a generic “hi” prompt. Current retrieval excludes
  those items, consistently with the Phase 22 relevance and inference rules.
  The tests were not weakened or changed; their expectations need a separate
  product decision if they are to be reconciled.
- The focused suites emitted one existing Starlette/httpx deprecation warning.
  Selective Ruff (`E4,E7,E9,F`), JavaScript syntax, and `git diff --check`
  passed.

The CSS-only screenshots and layout report under `outputs/phase22-preview/`
cover home, chat, and settings (including expanded memory controls) at
800×1280, 1280×800, 1280×720, and 360×640. The fixture does not load the avatar,
real memory, or a live service. It found no document-level overflow, but cannot
certify actual touch feel or avatar framing.

## Limits and later acceptance

The model's actual reliance on a supplied record is not directly observable;
the cue says *available*, not *used*. Historical reply records do not retain
that cue after reload. The current context window uses the last 20 turns, so a
long single conversation can lose its earliest turns without a rolling
summary. Semantic recall thresholds were not guessed or retuned without model
measurements. If SQLite is unavailable, chat still runs with degraded context
and no false saved-context cue.

Before a later authorized deployment, compare the exact diff and runtime
revision/configuration. On Venus's 10-inch screen:

1. In portrait and landscape, open Room → Review saved memories. Verify the
   controls are reachable by touch, the admin token is required, and closing
   Settings clears it. Check that the ordinary sign-in cookie alone cannot
   export or mutate memory.
2. Use a disposable, non-sensitive saved record. Ask a topical question and an
   unrelated one; inspect the optional context cue. Correct the record, then
   refresh a second signed-in browser and confirm the correction. Forget it,
   repeat the topical question, and confirm the old wording never returns via
   saved memory, summary, or retrieval. Export retained memory deliberately.
3. Reload today's chat and use New chat. Confirm history continuity and a fresh
   thread respectively. Test a memory-store outage in a safe local/staging
   setup, not by damaging the production database.
4. On the Gaming PC only when it is safely available, compare ordinary chat
   and user-invoked Deep Think for a saved topic; read the actual answering
   route from each result. Do not infer model placement from the browser label
   or load/unload models for this check.
5. Physical microphone, speaker, and avatar checks remain outstanding from
   earlier handoffs. Do not resend the Phase 21 live smoke-test message.
