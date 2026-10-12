# Phase 14 — Local health evidence review

2026-10-11. First local implementation slice of the
[roadmap](../specs/phase-14-19-roadmap.md); Phase 14 is not live-complete.
All prior uncommitted work remains in place. No remote probes, model loads,
deployment, commits, pushes, service restarts, mounts, or network changes.

## Changes

- `/health` now exposes `checks_state` (unknown, passing, failing, skipped,
  stale, unavailable), `checks_skipped`, `checks_last_run`, and a safe
  `checks_error`. An unreadable recorder returns degraded instead of a false
  `ok`, while remaining an HTTP 200 liveness response.
- A new result no longer refreshes the apparent age of another check's old
  result: recorder tallies include `oldest_run`, the API checks that age, and
  the existing internal condition evaluator checks each result's age.
- The console shows individual verdicts, observations, measurement times,
  and failure-since times. Skipped checks and stale historical passes do not
  receive a green badge. Empty results say “not yet checked”; failure to build
  the dashboard says “checks unavailable”. Observed text remains HTML-escaped.
- The home page displays the evidence state instead of an ambiguous zero
  failures. Its independent `/health` poll has a ten-second timeout so a slow
  model-status request does not freeze the health label.

## Deliberate distinctions and remaining scope

`status` is still a liveness/degradation signal, not proof of full readiness:
an empty store or deliberately skipped checks can return `status: ok`, but
their `checks_state` explicitly says unknown/skipped. Failures, stale scheduled
checks, and an unreadable recorder degrade liveness status. Consumers claiming
that checks passed must examine `checks_state`.

Existing age policies remain: the API's scheduled-check alarm uses three
configured intervals and is disabled when scheduled checks are disabled; the
console uses that interval or a three-hour display-age fallback; internal
condition assessment retains its three-hour bound. These policies are now
applied to individual result ages. Unifying the separate freshness policies is
a remaining review item; this change does not claim identical thresholds.

Still open: verify real GPU placement and speed, backup and isolated restore,
and an independent Venus admin path. Prior-session evidence remains that
`backup-recent` failed, `/srv/ai` needs the real backup disk mounted, and SSH
port 22 timed out despite a DERP Tailscale ping response. Do not create a
root-disk substitute backup directory. Gaming PC stays vision-only; its reported
resident `qwen2.5vl:7b` was not re-probed here.

## Verification

147 distinct focused tests passed: 107 health/observability tests, 39
console/home/history tests, and one browser health-poll test. The final
in-memory evidence/browser subset also passed 79/79 after its last changes.
Home and console JavaScript syntax, scoped Ruff lint, and `git diff --check`
passed. Mypy retains the same seven errors in four untouched files reported
in the Phase 13 handoff; no new type errors were reported. The existing
FastAPI/httpx TestClient deprecation warning remains. This was not a full-suite
run or live-machine validation.

Regression coverage
includes unreadable/empty stores, skipped results, mixed fresh/stale results,
console HTML escaping, browser health timeout, and existing approval/history
behavior. Tests use injected or in-process backends, not the remote machines.
