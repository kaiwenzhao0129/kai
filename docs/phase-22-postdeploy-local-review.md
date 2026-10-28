# Phase 22 live finding follow-up — local review

2026-10-27, based on deployed `eb740f8`. This branch starts from that merged
revision. The user's live review reported 11 passing Console checks, a correctly
disabled Deep Think control, a working Chats picker and reload, and a saved
context cue with six items after a short greeting. The submitted wording and
completed-turn metadata were not inspected, so the exact live cause is unproven.
Those are user observations, not measurements repeated here. Chat 77 already
contains the test greeting; do not send it again. This review did not connect
to either machine, inspect
private memory, use hardware, or deploy.

## Local changes and evidence

- The old greeting filter matched only exact strings such as `hi` and
  `hello kai`. A natural greeting with a pleasantry could reach vector search.
  `is_small_talk()` now gates both the memory retrieval entry point and backend
  prompt assembly. It is intentionally narrow: a greeting followed by a topic
  or explicit request to resume still searches. Synthetic tests use an embedder
  that would otherwise match every record, and cover varied greetings, an
  unrelated question, topical recall, a completed SSE turn, and a greeting
  with explicit resume.
- The optional cue now says **Saved context supplied**, and its expansion
  explains that the records may not have influenced the answer. It counts only
  saved records in the backend's completed-turn metadata. Current conversation
  history remains part of the ordinary chat context and is not counted in it.
  No private memory wording was printed or logged for this review.
- A controlled wardrobe test exposed a race: while an accessory in one saved
  look loaded, selecting the Café uniform skipped its saved look because a
  global `applying` flag suppressed the new set's event. Preset application now
  queues the latest set selection and stops applying old fields after a set
  change. It does not write, reset, or delete any saved look. The test exercises
  switching back during the pending load and checks the uniform state.
- The spring-bone warning originates from three-vrm's dependency sort when
  spring-joint dependencies form a cycle, as documented in the prior handoff.
  The VRM asset is absent from this source checkout. Its specific joints and
  effect on hair or skirt motion cannot be verified locally, so the model and
  library remain unchanged. The prior live observation established that the
  avatar rendered while the warning appeared; it did not establish motion
  correctness.

## Local validation

The wider focused suite for memory context, semantic retrieval, continuity,
history, streaming, Deep Think UI mocks, and wardrobe presets passed:
**122 passed, 1 Starlette/httpx deprecation warning** (139.80 s). Selective
Ruff (`E4,E7,E9,F`), targeted mypy for the two changed Python modules,
`node --check` for the wardrobe preset module, and `git diff --check` passed.
The extracted home-page script also passed `node --check`. A full Ruff check on
the touched Python files still reports **54 E501 line-length errors** on
pre-existing lines in the embedded page and memory module; the new lines have
no Ruff findings. The selective check covered syntax and undefined names.
The suite uses synthetic local records and simulated browser controls; it is
not a production conversation or physical-device test.

## Physical acceptance still needed

On Venus's 10-inch display, while signed in:

1. At portrait and landscape sizes, look at Kai's full head and body on Home,
   Chat, and Wardrobe; try the main touch controls and confirm they remain
   reachable without accidental scrolling or a hidden face.
2. Switch Café uniform → another outfit → Café uniform slowly, then quickly;
   compare the same hair, layers, accessories, and saved-look badge before and
   after. Refresh and compare again. Do not press Reset or Save look for this
   check. Record any mismatch and the selected set/variant, without copying
   private preset contents.
3. In a future authorized deployment session, use a disposable, non-sensitive
   test record to check that small talk has no saved-context cue, a topical
   question has the appropriate cue, and an explicit resume gets the recent
   summary. Do not resend the greeting already in Chat 77.
4. Tap Listen only when ready to test the microphone. Confirm permission and
   unavailable messages, speech capture, processing, and an audible reply.
   Interrupt playback and confirm silence. The guide must not request a mic
   permission on its own.
5. Read camera status and privacy controls without enabling capture. If a
   camera check is desired later, obtain separate consent before changing it.
6. Capture the browser console warning stack and avatar asset identity; watch
   hair and skirt motion through idle and movement. A warning without visible
   motion failure should be recorded separately from a broken animation.

Deep Think unavailable/available states and Chats navigation remain covered by
local mocks. Physical microphone, speakers, camera, touch response, and real
avatar rendering remain unverified in this local review.
