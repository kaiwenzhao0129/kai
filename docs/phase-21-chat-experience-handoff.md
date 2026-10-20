# Chat experience and failure recovery — local handoff

Updated 2026-10-20. This is local source work on `feat/kai-character-action-clearance`
at `96e672e`; it has not been deployed or pushed. Venus and the Gaming PC were
not reconfigured or restarted.

## Live check

The deployed home was reviewed in the authenticated browser. The current build
loads the Soft studio, offers Room / Talk / Character-only views, and exposes
Deep Think in the chat composer. Opening Talk loaded Kai and the conversation
panel. One harmless smoke-test turn received a normal reply in about three
seconds. That test message now remains in the live current-day conversation; it
was a short system-check prompt, and no other chat was sent. After refresh,
both the test prompt and Kai's reply reappeared in that conversation. The client
showed Kai speaking, but physical speaker output was not checked. The browser
console reported one `three-vrm` spring-bone circular-dependency warning; this
review did not establish that it affects the avatar.

## Local changes

- The chat composer puts the message field on its own full-width row in the
  landscape split view. The microphone, New chat, Send, and Deep Think controls
  stay together beneath it. Portrait and narrow layouts retain their existing
  compact composer.
- Chat now has a polite live status line for history sync, thinking, tool work,
  reply completion, elapsed time, interrupted turns, and required approval.
- Completed streamed replies show the route and model sent in the backend's
  `done` event (for example, the selected node and model). No inference host is
  guessed from the browser's device label.
- The client now parses SSE `error` frames. Previously it ignored failures sent
  after HTTP 200, which could remove the spinner and leave a blank turn looking
  successful. A stream that ends without an answer is also surfaced as a
  failure. The saved prompt gets a **Check and retry** action; it checks history
  before resending and preserves Deep Think when that was the original action.
- Retry will not overwrite a different draft. Session/sign-in, busy, and
  connectivity failures use plain-language explanations while server-provided
  recovery hints remain visible.

## Validation

- Focused UI/history/backend/streaming tests: **45 passed**, with one existing
  Starlette/httpx deprecation warning.
- A CSS-only preview checked home, chat, and settings at 800×1280, 1280×800,
  1280×720, and 360×640. Its assertions found no document-level overflow at
  those sizes. This fixture omits Three.js and cannot validate avatar framing,
  microphone access, speech playback, or physical touchscreen feel.
- Preview images and the layout report are under `outputs/phase21-preview/`.
- The response-route badge and failure retry path are covered at the local
  source/helper level; they were not exercised against a failing production
  request. The live smoke test only confirmed the successful ordinary chat
  path.

## Acceptance still needed

Review the diff and local preview first. On the actual Venus monitor, try the
two composer layouts, a real response, Deep Think when the Gaming PC is safely
idle, and an intentionally unavailable model in a non-production test setup.
Confirm the Retry action preserves the message and avoids duplicate turns. Test
physical voice playback separately; a page status is not proof that a speaker
produced audio. Do not deploy until the owner reviews and explicitly requests
the deployment.

## Final local review — 2026-10-20

This review kept the Phase 20 handoff edit and all prior `outputs/` files in
place. The layout and stream work above was refined after inspecting the actual
frontend submit path, backend SSE `done`/`error` payloads, and conversation
history route. No live chat message was sent during this review.

- The full-width input rule now applies only to landscape side-by-side chat;
  portrait and narrow layouts keep their existing composer rules. The status
  line does not get replaced by periodic sync polling during an active turn.
- The browser requires a `done` frame and nonblank answer (except an approval
  stop), handles a late SSE `error`, and stops queued speech on failure. The
  route badge comes from `done.route.node` and `done.route.model`. A saved
  history turn's `device_id` is only a sender label, never an inferred answer
  host. The history API does not currently persist the answering route, so a
  route badge is visible for the live streamed turn but cannot be reconstructed
  after a reload.
- Before any request, the client counts identical user turns in that
  conversation. A failed request retains this baseline and its ordinary/Deep
  Think mode in browser session storage. Retry first fetches history: a new
  matching turn restores the conversation without resending; unchanged history
  permits a retry in the original mode. If history is unavailable, the
  conversation changed, or an old session lacks the baseline, automatic retry
  is blocked. A different draft is kept intact. Old failed bubbles are removed
  when a verified retry actually begins.
- This count is a conservative duplicate guard, not a server idempotency key.
  Another browser sending the *same text* in the same conversation while the
  first delivery is uncertain can make the guard treat it as delivered. It errs
  toward avoiding duplicate sends. A future backend request ID would provide
  exact matching across devices.

Validation: **47 passed**, one existing Starlette/httpx deprecation warning,
across `test_home_chat_recovery.py`, `test_home_redesign.py`,
`test_home_history.py`, `test_backend_home.py`, and `test_streaming.py`.
Targeted Ruff syntax/import checks (`E4,E7,E9,F`) passed. The repository's
full-file Ruff style check still reports 42 long lines in the embedded
HTML/CSS/JS page (43 at HEAD before this work); no complete lint pass is claimed.

The CSS-only fixture in `outputs/phase21-chat-review/` checked home, chat,
and the three settings views at **800×1280, 1280×800, 1280×720, and 360×640**.
All checked documents fit their viewport. In chat, the input occupied its own
row (input width 744/459/459/308 px respectively), and all four controls were
below it with at least 44 px height. Screenshots and `layout-report.json` are
in that new directory. The fixture replaces the 3D avatar and makes no claim
about real rendering, physical touch, microphone, or speaker output.

For physical acceptance after a separately authorized deployment: on the
Venus 10-inch screen, inspect landscape and portrait composers; send a new,
harmless ordinary turn and confirm the live route badge against its `done`
metadata; test Deep Think only when its compute target is available; simulate
an unavailable model in a non-production setup and verify that the prompt is
kept, retry checks history first, and a different draft survives. Test Listen
and audible playback on the actual microphone and speakers. Do **not** repeat
the smoke-test message already stored in today's deployed conversation.
