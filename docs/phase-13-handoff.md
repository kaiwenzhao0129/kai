# Phase 13 — Day-in-the-Life Reliability & Expressiveness

Local review on 2026-10-09. This continues the existing surfaces and routing;
it adds no subsystem. The checkout remains on `main`, with its original 25
modified files preserved and completed in place. No commit, push, deployment,
remote connection, service restart, firewall change, model load, or machine
configuration change was performed.

## Local changes

- Same-day chat restoration uses the browser's local calendar day and keeps
  only conversation ID/day in local storage, not a copied transcript. Sending
  waits for restoration before adding bubbles. New chat invalidates late
  history responses, clears the view, stops speech, and lazily creates a fresh
  conversation on the next message. An outage retains the existing ID; a
  deleted conversation releases it. Previous-day IDs are not restored.
- Signed-in console observations, candidates, and advice use the existing
  cookie. Approval, confirmation, promotion, forgetting, and arbitrary turn
  writes remain bearer-token-only. History access permits reading turns for a
  known conversation ID; the same-day restriction is browser behavior, not a
  server authorization boundary.
- Touch-sized controls, visible layout/controls buttons, and narrow-screen
  wrapping complete the existing kiosk/UI changes. Pet posts once and locates
  its hearts at the head even without a preceding pointer hit-test. Feed/hug
  clear the backend's held-object context; their markers reach the model's
  motion instructions. Cup sipping keeps its grip, raises/lowers smoothly,
  tilts the cup during the sip, and initializes its prop state on restoration.
- `gaming-pc[vision-only]=ollama@URL` excludes the satellite from every
  non-vision task, including explicitly pinned models and both routing
  priorities. Live camera startup and the offline validator require that role,
  Ollama, and alignment with `KAI_VISION_BASE_URL`. Generation health checks
  use only already-resident vision on a scoped satellite, never an installed
  chat model or vision deliberately unloaded by the workload gate.
- Missing, blank, or unreadable mood transcripts retain the default reference;
  availability reports use the same selection rules. Persona voices stay
  separate. Existing SoVITS-to-Piper fallback remains intact.

## Evidence and validation

**370 distinct focused tests passed across the broad run and targeted reruns.**
The 369-test broad run passed 368 and exposed a Windows encoding failure in
the existing Node sentence-splitter harness. Setting its subprocess encoding
to UTF-8 fixed that failure; the final Node/history/validator/pose group passed
17/17, including the additional gesture-curve test. Home-page checks also
passed 15/15 after the final layout changes. These are focused tests, not the
repository's full suite. Backends are fakes; validator tests call only its pure
configuration check. The machine validator itself was not run.

- All six changed/generated JavaScript surfaces passed Node syntax checks.
- `git diff --check` passed. Ruff formatting passed for all 27 changed/new
  Python files.
- Scoped Ruff lint retains two pre-existing `B009` findings at
  `src/kai/backend/mood.py:125-126`, verified against `HEAD`. No new lint
  diagnostics remain in the scoped files. Full `src tests` lint reports 38
  existing findings; it is not a clean repository-wide gate.
- Mypy reports seven errors in four unchanged files: `tools/builtin/system.py`
  (`getloadavg` on Windows), `speech/voice.py` (connection type/unreachable
  paths), `memory/__init__.py` (sort key), and `backend/routes/device.py`
  (dictionary unpacking). These remain outside this local change.
- FastAPI's existing httpx TestClient deprecation warning remains.

Coverage: backend home/login/console/avatar, observed-memory console reads,
hand gestures and pose curves, config/router/health probes, mood references,
voice/fallback/voice health, history races, camera configuration, and the
sentence splitter. The first pass also caught the missing feed/hug motion
preamble; that was fixed before the broad rerun.

Performance evidence reviewed: `docs/brain.md` records Qwen3:14B Q4_K_M at
**65.7 tok/s**, 16,384 context, FlashAttention and q8_0 KV, versus **10.2 tok/s**
at 32,768. These are historical measurements, not results from this session.
`docs/speech.md` also records why GPU voice loading order can displace chat.
No VRAM/context/quantization setting was changed. Rocinante/quantization and
GPU voice benchmarks are deferred because this session is local-only.

## Next authorized machine session, in order

1. Resolve the existing access/storage blockers before attempting live changes.
   The prior session reported Venus `/health` answering with only
   `backup-recent` failing. `/srv/ai` needs the **real backup disk mounted**
   before `~/kai/deploy/kai-backup.sh` can run. Never create a substitute backup
   directory on the root disk. Venus answered Tailscale ping through DERP,
   while SSH port 22 timed out. Neither condition was re-probed here.
2. Review and authorize deployment separately. Configure the explicit
   vision-only role using the verified reachable Gaming PC URL; existing
   unscoped live-camera configuration will now fail startup with an actionable
   error. Do not reload chat models on that PC. The prior-session report says
   its only resident model is `qwen2.5vl:7b`; this was not re-measured here.
3. On the actual touch display: reload a same-day conversation, choose New
   chat during a slow restore, send text/voice, read the console without a
   bearer box, verify approvals still demand the token, then pet/feed/hug/drink.
   Watch cup-to-mouth alignment and hand contact on the deployed avatar in
   portrait and landscape. Local numeric pose tests do not establish visual
   naturalness on that rig.
4. Confirm SoVITS default audio and fallback, then supply the missing
   owner-provided `happy`, `sad`, and `angry` recordings: 3–10-second WAV,
   exact UTF-8 transcript, and language sidecar if not Japanese. The prior
   session produced valid SoVITS audio but found none of those mood references.
   No personal reference audio was generated or synthesized here. See
   `docs/speech.md` for paths and mount requirements.
5. Only with machine access and explicit authorization, benchmark Rocinante
   quantization or GPU voice while measuring chat throughput, VRAM placement,
   context, and both loading orders. Keep the documented 16K setup until real
   measurements justify a change. Then run the existing daily-life snapshots
   before/after ordinary use; do not count local unit tests as a day lived.
