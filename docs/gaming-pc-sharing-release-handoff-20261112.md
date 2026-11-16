# Gaming PC GPU-sharing release handoff — 2026-11-12

## Live camera-gate diagnosis — 2026-11-16

- PR #234 is merged at `3b733ee`; Venus `kai-backend.service` is active and
  `/health` returns HTTP 200. The deployed camera monitor and PC telemetry
  endpoint are reachable over Tailscale. Venus binds backend HTTP to its
  Tailscale address, so `127.0.0.1:8765` is not a valid health-check target.
- The camera remains off: authenticated `/vision/camera/live` reports
  `enabled=false`, `camera_active=false`, `state=disabled`. Venus has two V4L2
  nodes (`/dev/video0` and `/dev/video1`); the backend account has read/write
  ACLs on them, and `ffmpeg` is installed. No frames were retained.
- Root cause of the failed one-shot check: the Gaming PC status endpoint
  reported `age_seconds=7.6` and `gpu_eligible=true`, but its `sampled_at`
  timestamp appeared 15.2 seconds old when compared with Venus time. Venus
  therefore classified the same sample as stale and rejected the authorized
  one-shot `/vision/camera` request with HTTP 503 before capture. The direct
  `10.10.10.2:11435` status route timed out, but the configured status and
  Ollama URLs use the reachable Gaming PC Tailscale address; the direct route
  is not the current configured path. At the time of the check the GPU reading
  was 9.8% (below the 10% policy), with the PC monitor marking it eligible.
- Local fix: `CameraMonitor` now uses the PC monitor's own `age_seconds` field
  for freshness when present, while requiring a valid timestamp and failing
  closed on invalid age data. Old monitors still use the timestamp fallback.
  Added regression coverage for clock skew, stale age, and malformed age.
- Validation on the local Windows checkout: `tests/test_gaming_pc_sharing.py`
  passed (**9 passed**); scoped Ruff check, format check, and `git diff --check`
  passed. One existing Starlette/httpx deprecation warning remains. This fix
  is not yet merged or deployed; the full Venus release gate and backup have
  not been run. The one-shot request returned 503, so no image was captured;
  monitoring stayed disabled.

## Candidate release state — historical snapshot (2026-11-13)

- Candidate branch: `feat/kai-gpu-sharing-local-gate-20261112`
- Candidate base before the local PowerShell fix: `65c8fabd62866fca06009b2ea098ada695eb36ef`
- First full-gate candidate revision (before the stale test bound fix): `18ecc91`.
- Base: `origin/main` at `df4e70d`
- Release status: **local candidate only; not merged or deployed**.
- The older dirty worktree and its captures remain untouched. PR #233 is unrelated
  and was not changed.
- GitHub-hosted checks failed before starting runner steps in the prior attempt.
  The account’s Actions usage was near its allowance, but the exact billing cause
  was not confirmed. Per the owner's choice to use the existing Venus-hosted
  release gate, the latest candidate commit carries `[skip ci]`; the full local
  gate on Venus is still mandatory before merge or deployment. The normal
  GitHub workflow remains enabled for future changes.

## Live evidence after PC installation

- Candidate backend is **not deployed**. Venus runtime remains at `df4e70d`; its
  authenticated `/health` returned HTTP 200 with `status=ok`. The app
  checkout is clean. Its `/vision/workload` still returns the old, limited
  schema without the new GPU/CPU/RAM telemetry fields, so the Console/chat
  upgrade remains pending Venus deployment.
- The installed Windows monitor hash matches the candidate source:
  `52C0120846F0B9357A45452D571617EF91544188DAD02AE1C11D29B3EA907DA0`.
  The scheduled task is Running and includes
  `-ModelServerExclusiveToKai`. The status listener is bound to the PC's
  Tailscale address on port 11435, and the dedicated inbound rule is enabled
  and scoped to Venus.
- The two broad inbound `ollama.exe` allow rules are now disabled; the two
  Venus-scoped TCP/11434 rules remain. The verified firewall rollback record is
  `C:\ProgramData\Kai\firewall-backups\ollama-rules-20261112-194620.json`
  (SHA-256 `17ACDC31DD990E7CA4308BC12B3208957B01FB20DB7C38112150A766631821C5`).
  The installer's verified backup is
  `C:\ProgramData\Kai\backups\workload-20261112-194627`.
- A fresh read-only request **from Venus** to the new PC `/status` endpoint at
  `2026-11-13T03:57:21Z` returned fresh telemetry (10 seconds old): GPU and
  external GPU 8.5%, CPU 22%, RAM 30,041 MiB used / 33,051 MiB available,
  `busy=false`, and `gpu_eligible=true`. GPU attribution explicitly excludes
  Kai's own model processes. A separate run of Venus's current validator passed
  the workload endpoint, Ollama model availability, and the direct 2.5 GbE
  path (2,500 Mbps, TCP/11434 open). This is a point-in-time idle sample, not a
  guarantee about later gaming load.
- An authenticated read of `/vision/camera/live` reports `enabled=false`,
  `camera_active=false`, and `state=disabled`. No frame was read. The validator's
  `KAI_CAMERA_LIVE_ENABLED` configuration check is true, but the persisted
  runtime control is still disabled; keep the latter as the effective state.
- A direct PC self-request to port 11435 was blocked, as expected: the firewall
  only allows Venus. The corresponding request from Venus succeeded.

## Changes in the candidate

1. The Windows monitor now samples GPU and CPU/RAM telemetry in a background
   job and serves a fresh atomic cache. Venus no longer performs the expensive
   GPU probe on every request.
2. Whole-card external GPU use below 10% must remain stable for 15 seconds before
   Kai can start new work. At or above 10% it blocks admission and requests a
   safe yield after 3 seconds. Unknown attribution, stale samples, CPU/RAM
   pressure, and protected sessions fail closed.
3. A generic foreground `busy` result no longer overrides fresh attributed
   whole-card GPU use. Locked or unreadable Windows input desktop state and
   known photo/video editors still protect the PC, so the fallback does not
   bypass the lock-screen privacy guard.
4. The Console and the read-only `gaming_pc_status` chat tool expose sample age,
   total GPU, external GPU, CPU/RAM, link/model availability, and admission
   state. Unsupported FPS and VRAM-use fields are explicitly labeled
   unavailable; no values are fabricated.
5. A bearer-token-only stop/resume control blocks new PC work and waits for
   active work before releasing Kai’s vision model.
6. Workload probe errors no longer echo raw exception text or endpoint URLs.
7. `restrict-ollama-firewall.ps1` is a reviewed, reversible helper. It has been
   applied on the PC: only the two broad Ollama app rules were disabled; the
   Venus-scoped port rules remain. The verified backup and rollback path are
   recorded above.

## Validation record

- Windows PowerShell workload tests: **43 assertions passed**.
- Windows installer `-PreflightOnly`: passed; original task and narrow workload
  firewall rule are retained.
- Firewall helper PowerShell parse and `-PreflightOnly`: passed; no changes.
- Python 3.12 full Linux suite on candidate `a555eef`: **2,333 passed, 44
  skipped**, one existing Starlette/httpx deprecation warning.
- Python 3.12 focused regression set after the error-redaction change:
  **179 passed, 2 skipped**, one existing warning.
- Python 3.13 lint and format: passed (441 files formatted); mypy passed (176
  source files).
- Python 3.13 focused regression set on final backend code: **179 passed, 2
  skipped**, one existing warning.
- A duplicate full Python 3.13 run was canceled at about 12% after the full
  3.12 run passed; it had printed no failures. It is recorded as canceled, not
  passed.
- Python 3.13 formatting initially caught one line-length issue in the new
  error message; that was corrected, and final format/lint/type/focused-test
  checks passed.
- After the full 3.12 run, the probe-error privacy fix received a focused 3.12
  run; the final redaction wording then passed the 3.13 focused suite. The later
  Windows firewall helper passed its PowerShell parse and live preflight, with
  no firewall changes. Venus `deploy.sh`’s full Python 3.14 deployment gate has
  **not** run.
- Owner-run Windows PowerShell 5.1 attempt: the preflight passed, then rollback
  record verification rejected the JSON backup before any firewall rule was
  changed. Root cause was PowerShell 5.1 array unrolling from wrapping
  `ConvertFrom-Json` in `@(...)`. The saved record itself is valid. The helper
  now parses the top-level array directly and validates each entry explicitly.
  The existing backup was validated with Windows PowerShell 5.1; the corrected
  helper's Windows PowerShell 5.1 preflight passed, the helper parser passed,
  all **43** workload/startup assertions passed, and `git diff --check` passed.
  The owner reran the corrected helper successfully. Windows PowerShell 5.1
  preflight passed, the rollback JSON was verified, and the broad Ollama rules
  were disabled. The monitor install created a verified rollback backup and
  started the task with `-ModelServerExclusiveToKai`.
- Full Venus Python 3.14.4 candidate gate at revision `18ecc91`: Ruff check,
  formatting, and mypy passed. Pytest completed with **2,351 passed, 43
  skipped, 1 failed** in 2,588 seconds. The sole failure was
  `test_the_real_builtin_toolset_is_charged_realistically`: the unchanged test
  capped a five-tool estimate at 700, while the current estimate is 723. The
  same test fails on the unchanged `origin/main` base (`703b4fb`) with the same
  value and five tool names, so this is a pre-existing stale bound, not a
  candidate regression. The assertion is being corrected to keep the five
  tools explicit and the conservative estimate bounded. On revision `86a9ceb`,
  the focused budget suite passed (**32 passed**), with Ruff check and format
  passing for the touched files.
- Corrected full Venus gate on code/test revision `f67b4e5`: Ruff check passed,
  all **442 files were already formatted**, mypy passed for **176 source files**,
  and pytest passed with **2,352 passed, 43 skipped, 1 warning** in 2,587.28
  seconds. The warning is the existing Starlette/httpx deprecation. The final
  merged revision must still pass `~/kai/deploy.sh`'s pre-restart gate.
- Post-install Windows checks: source and installed monitor SHA-256 both match
  `52C0120846F0B9357A45452D571617EF91544188DAD02AE1C11D29B3EA907DA0`; task
  state is Running; listener is active on `100.114.70.81:11435`; the scoped
  firewall rule is enabled and there are zero enabled broad inbound Ollama
  allow rules.
- Read-only Venus-side checks at `2026-11-13T03:57:21Z`: health returned HTTP
  200/`ok`; authenticated camera status is disabled with no active capture;
  the new PC status endpoint returned a fresh 10-second sample, idle and
  GPU-eligible at 8.5% GPU, with CPU/RAM telemetry. Venus's deployed
  `/vision/workload` still omits those new metrics because the candidate backend
  has not been deployed. The current Venus validator confirms the PC workload
  endpoint, vision model availability, and the direct 2.5 GbE link at 2,500
  Mbps; its readiness result describes configuration/model reachability, not
  camera capture being active.
- This host's direct unauthenticated request to Venus `/vision/workload` returned
  HTTP 401 as expected. A read-only SSH request from Venus to the PC succeeded;
  the monitor firewall intentionally permits Venus only.

## Candidate release actions — historical snapshot (2026-11-13)

PC-side installation and firewall restriction are complete. Do not rerun the
mutating installer or firewall step unless a rollback/reinstall is intentional.
Their verified backups are:

- Firewall rules:
  `C:\ProgramData\Kai\firewall-backups\ollama-rules-20261112-194620.json`
  (SHA-256 `17ACDC31DD990E7CA4308BC12B3208957B01FB20DB7C38112150A766631821C5`).
- Monitor and task: `C:\ProgramData\Kai\backups\workload-20261112-194627`.

To roll back only the firewall restriction, run from an **Administrator
PowerShell** in the candidate worktree:

```powershell
Set-Location 'C:\Users\kaiwe\Documents\Codex\2026-10-05\cla\work\kai-gpu-sharing-local-gate-20261112'
.\deploy\windows\restrict-ollama-firewall.ps1 -RollbackFile 'C:\ProgramData\Kai\firewall-backups\ollama-rules-20261112-194620.json'
```

If the monitor/task needs rollback, use the procedure in `docs/vision.md` and
the backup directory above. The remaining release work is on Venus: finish
PR integration, prepare a fresh
`kai-backup.sh` data snapshot and protected `.env` configuration copy, confirm
rollback to the previous main revision, then deploy only through
`~/kai/deploy.sh` with `KAI_SKIP_WARMUP=1`. That script runs the full suite on
Venus Python 3.14 before restarting the backend; the full gate must pass before
the restart. Verify health and deployed SHA afterward. These backups and Venus
deployment remain pending.

## Prioritized next upgrades

| Priority | Work | State / acceptance |
|---|---|---|
| P0 | Release the PC sample-age clock-skew fix | Local parser and regression tests are ready; Venus release gate, fresh backup, merge, and deploy remain pending. |
| P1 | Complete the one-shot camera acceptance | After the parser fix is deployed, verify a fresh PC age below 12 seconds and GPU below 10%, then make one authorized one-shot request. Keep persistent monitoring disabled. |
| P1 | Validate sustained GPU admission and Kai’s status answer | Observe several fresh samples and verify Console/chat wording, threshold blocking, and stale/unknown behavior. |
| P1 | Keep Ollama network access scoped to Venus | Complete on PC; two broad rules are disabled, two Venus-scoped port rules remain. |
| P2 | Add reliable AMD VRAM-used telemetry | Current UI reports capacity when available and says usage is unsupported. Add a real supported source with measured validation; never estimate. |
| P2 | Add FPS only from a trustworthy, consented source | System-wide FPS has no safe generic source. Keep unavailable until a game/source is selected. |
| P2 | Repair Venus NVIDIA driver/library mismatch | Previously observed `nvidia-smi` mismatch; requires a separate maintenance window, backup, exact driver plan, and rollback. No driver changes made. |
| P2 | Restore GPT-SoVITS voice reliability and emotional prosody | Historical voice failures exist; container is running, but current service-level synthesis acceptance remains open. |
| P3 | Review camera quality and calibration | Camera stays disabled unless owner enables it; use approved local samples only and report measured results. |
| P3 | Improve full-body character motion | Inspect the deployed rig and motion transitions after this release; measure limb/contact/idle improvements in local preview, then require touchscreen acceptance. |
| P3 | Grow confirmed context and proactive check-ins | Extend existing memory/follow-up systems with confirmation, correction, forget, pause, quiet-hours, snooze, and dismiss controls. |

## Release boundary — historical snapshot (2026-11-13)

PC installation and firewall restriction are complete and verified. No merge,
fresh Venus backup, or Venus backend deployment has occurred. Camera observation
remains disabled. The local candidate and all prior dirty work remain intact.
