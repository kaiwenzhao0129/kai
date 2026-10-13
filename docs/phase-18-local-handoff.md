# Phase 18 local handoff — Console clarity and optional Deep Think

Prepared locally on 2026-10-12 from deployed Phase 17 commit `24f9180`.
No Venus or Gaming PC commands, service restarts, model downloads/loads, network
changes, or deployment were performed for this phase. Phase 16 remains complete;
the Phase 17 physical acceptance checks remain open. The roadmap moves bounded
routines to Phase 19 and companion refinement to Phase 20.

## Behavior and boundaries

- `/console` remains the existing server-rendered HTML page. Overview, Systems,
  Activity, and Approvals now have a responsive navigation and layout. The
  header is timestamped and summarises recorded health conservatively.
  Unreadable, stale, unknown, skipped, and failing checks are not presented as
  healthy. Dynamic Venus and Gaming PC cards read the existing compute endpoint
  and the read-only `/vision/workload` endpoint. The PC card separates model
  reachability from a definite idle signal and labels stale/unavailable reads.
  Alerts provide a next diagnostic step; live work comes from current in-flight
  model telemetry and the camera status endpoint. The PC workload and model
  observations have separate timestamps; GPU utilization is explicitly marked
  unreported where telemetry cannot provide it. The console renders counts of
  pending personal-memory items, not their content. Run approval still requires the bearer token and the
  existing `/runs/{id}/approve` path; the cookie scopes are unchanged.
- Ordinary chat remains on Venus. A separate **Deep Think** button in the
  existing home conversation sends one explicit turn to
  `POST /chat/deep-think`. It sends only the current prompt and an optional
  bounded, explicitly supplied context. It does not ship unrelated history,
  memory records, tool schemas, or approval tokens. Venus records the result
  in the current conversation with its answering node/model, and the UI shows
  that attribution below the reply, including on touch devices. Busy,
  ambiguous, unreachable, unconfigured, or failed PC
  paths answer on Venus with a visible notice. The remote adapter receives no
  tool descriptions and has no execution path.
- `KAI_DEEP_THINK_ENABLED=false` is the default. Enabling it in a future
  authorized rollout requires a `gaming-pc[vision-deep]` Ollama node whose URL
  matches both `KAI_VISION_BASE_URL` and `KAI_DEEP_THINK_BASE_URL`, a configured
  model, and the existing `KAI_CAMERA_WORKLOAD_URL`. The normal router excludes
  both `vision-only` and `vision-deep` from ordinary chat. The camera and
  explicit vision routes share a local GPU lease with Deep Think; the second
  claimant waits/falls back rather than overlapping. A definite PC idle report
  is checked again after Deep Think takes that lease. Its model request uses
  `keep_alive=0` to release the GPU after the turn. External processes on the
  PC are outside this process-local lease; the workload endpoint must cover
  them, so live acceptance is required before enabling the feature.

## Workload timeout: next read-only checks

The Phase 17 deployment check on 2026-10-12 reported the PC model node online
but `GET /vision/workload` timed out. That is historical evidence from that
session, not a fresh probe here; a model API response does not establish an
idle workload monitor. In a separately authorized machine session, compare
the configured workload URL host/port with the intended private direct-cable
address; from Venus, run the read-only
`python3 deploy/validate-camera-workload.py --retries 3`, then test the exact
workload URL and PC Ollama `/api/tags` independently with short timeouts. Check
the Windows monitor process, its bind address, and the narrow inbound rule on
the PC. Compare the direct link and Tailscale paths without changing either.
Record timestamp, route, HTTP status/timeout, monitor JSON `busy`, and model
endpoint response separately. A missing or ambiguous `busy` value stays
unavailable; do not override the camera gate or infer idle from cached `/nodes`.

## Reproducible model comparison for later authorization

No model was downloaded, loaded, or benchmarked in this phase. Pin exact model
tags, quantization, Ollama version, runtime options, PC driver version, and
context before a future run. The [Ollama Qwen3.5 catalog](https://ollama.com/library/qwen3.5/tags)
lists 9B at about 6.6–7.6 GB and 27B at about 17–20 GB across its tags;
the [Qwen3 catalog](https://ollama.com/library/qwen3/tags) lists
`qwen3:14b-q4_K_M` at about 9.3 GB. These are published package sizes, **not**
measured GPU memory. The listed 27B packages already exceed the PC's documented
16 GB VRAM before runtime/context overhead; do not select it by parameter
count alone.

For each candidate (Qwen3.5 9B quantized and Qwen3 14B Q4), use the same
Kai-relevant reasoning, planning, code, and uncertainty prompts and blinded
quality rubric. At each tested context (start 8K, then 16K only if the first
fits), record cold and warm sample count, p50/p95 first token, generation
tokens/s, total response time, answer quality, exact GPU residency/VRAM, and
CPU spill. Repeat with vision idle and with vision active, expecting the shared
GPU gate to serialize or refuse work. Compare a deliberate CPU fallback only
after identifying its actual placement. Record the current Venus baseline in
the same run; historical 65.7 tok/s at 16K and 10.2 tok/s at 32K are not
current measurements. Decide on quality and usable latency together, then
keep or revert the candidate. No automatic model pull belongs in startup.

## Local verification and open acceptance

The broader local suite passed 232 tests with one Starlette/httpx deprecation
warning before the final display/test refinements. After those refinements,
the final Phase 18, backend vision, console, and camera validator set passed
54 tests with the same warning. Ruff F/I/B/UP/SIM passed on changed
Python sources, and scoped mypy passed on the new route, monitor, node route,
and config. Focused coverage includes conservative health/layout, stale and
unavailable PC card states, approval scope, Deep Think prompt minimisation,
conversation persistence, busy/unknown/offline fallback, explicit role
validation, GPU lease exclusion, existing vision behavior, and JavaScript syntax.
The browser layout, workload timeout cause, physical GPU sharing, model quality,
touch reach, and live performance remain unverified. Before a later deployment,
review the exact `.env` role change, verify the PC workload endpoint and real
backup state, run `KAI_TEST_SCOPE=phase18 KAI_SKIP_WARMUP=1 ~/kai/deploy.sh`
as the Linux gate, and test a deliberate Deep Think turn while
vision is idle and while it is active. Leave `KAI_DEEP_THINK_ENABLED=false`
until those checks and a separate deployment request are complete.
