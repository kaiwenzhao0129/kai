# Phase 22 consumer acceptance follow-up — local handoff

2026-10-27, `deploy/phase21-22` at starting revision `4c40b3c`.
The checkout was clean before this work. No deployment, push, Venus or Gaming
PC change, camera/microphone use, live chat message, or operation on a private
memory was performed. All memory tests used synthetic, local data.

## What changed

1. **Saved context relevance.** `Memory.context_for()` no longer pads topical
   search with important but unrelated preferences. `ContextBuilder` skips
   saved memories and earlier-turn retrieval for generic greetings. Only
   confirmed response-style preferences may shape a substantive answer without
   a topical match. Relevant saved facts and explicit requests to resume still
   work. `saved_records`, which supplies the optional **Saved context
   available** cue, now stays empty for greetings and unrelated questions.
   Active conversation turns remain available through the existing chat path.
   The two old “hi” assertions in `test_conversation_memory.py` already failed
   on the clean checkout; they expected an unrelated California fact and an
   unconfirmed preference. They were updated after confirming both product
   behavior and the retrieved context, while the topical and response-style
   recall tests remain.
2. **Deep Think.** The button starts disabled, polls the existing
   `/chat/deep-think/status` route, refreshes when the page becomes visible or
   comes online, and shows a short reason for busy/unknown workload, vision
   use, missing model, disabled route, or unreachable endpoint. A submit checks
   readiness again before it changes the draft or sends a request. Mocked UI
   and backend tests cover ready, busy, offline, and vision-only model lists.
   A workload can change between the UI check and the backend GPU lease; the
   backend's returned node/model and fallback notice remain authoritative.
3. **Conversation navigation.** A touch-sized **Chats** picker lists the last
   30 chats with date, ID, turn count, and a Current marker. Explicit selection
   moves the shared active pointer, including to an older-day chat, without
   creating or copying turns or clearing a draft. The existing New chat and
   same-day refresh behavior remain. The signed-in read-only cookie can list
   conversations; arbitrary memory changes and approvals remain token-only.
4. **Café uniform.** The old outfit transition used the user-toggle setter
   merely to hide built-in uniform layers, recording unwanted on/off choices.
   It now snapshots and restores those visual layer states without changing
   user overrides. The saved-look code also applies the current set's preset
   on initial load after refresh, provided the person made no intervening
   change. Startup waits for local outfit restoration before this preset load,
   avoiding a race. Existing saved looks are read but never reset or rewritten
   by this change. Synthetic tests cover both transition and refresh paths.

## Validation

- Broad focused suites for memory, context, chat/history, streaming, Deep
  Think, auth, wardrobe, and home: **252 passed, 1 deselected**, with one
  Starlette/httpx deprecation warning (218.47 s). The excluded test asserts
  Unix `0600` mode bits on a SQLite file; it fails on this Windows filesystem
  and was not modified. Eight targeted tests passed after the last additions.
- Selective Ruff (`E4,E7,E9,F`), new-test Ruff, targeted mypy (3 source files),
  JavaScript syntax for the home script and avatar/wardrobe modules, and
  `git diff --check` passed. A full style check still finds **60 line-length
  errors** across embedded CSS/JS and memory/store source, including lines
  that follow the existing compact UI style; a full format
  check would reformat four existing files. Those broad style changes were
  kept out of this review.
- A CSS-only Edge fixture passed overflow and touch-size assertions at
  800×1280, 1280×800, 1280×720, and 360×640. Screenshots and
  `layout-report.json` are in `outputs/consumer-review/`. It substitutes a
  placeholder for the avatar and has no backend or device connection.

## Spring-bone warning

The warning string comes from three-vrm's `VRMSpringBoneManager` dependency
sort when a spring-joint dependency graph cycles:
https://github.com/pixiv/three-vrm/blob/dev/packages/three-vrm-springbone/src/VRMSpringBoneManager.ts.
The Phase 21 live handoff records a warning while the avatar loaded, so the
warning did not prevent that initial render. This checkout contains no VRM
asset for identifying the offending joints or verifying hair/skirt motion.
No runtime effect beyond that historical observation is verified here. The
library and model were left unchanged to avoid destabilizing animation.

## Still to check before a separate deployment decision

On the actual Venus touchscreen, check greeting and unrelated-topic answers
for an absent saved-context cue using only a disposable test record; check a
related question and explicit resume. Switch chats, refresh, start a new one,
and return without duplicate turns. Confirm Deep Think's reason updates as
the Gaming PC's real status changes, without starting a model for this test.
Compare Café uniform appearance and saved-look badge before/after another
outfit and after refresh. Capture the spring-bone warning stack, asset identity,
and visible hair/skirt motion. Physical touch, voice, and real avatar behavior
were outside this local review.
