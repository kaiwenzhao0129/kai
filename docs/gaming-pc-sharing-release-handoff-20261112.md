# Gaming PC GPU-sharing release handoff — 2026-11-12

## Current release state

- Candidate branch: `feat/kai-gpu-sharing-local-gate-20261112`
- Candidate head: `3ac82f8609624164b70e5b63726847fc4637f3c7`
- Base: `origin/main` at `df4e70d`
- Release status: **local candidate only; not merged or deployed**.
- The older dirty worktree and its captures remain untouched. PR #233 is unrelated
  and was not changed.
- GitHub-hosted checks failed before starting runner steps in the prior attempt.
  The account’s Actions usage was near its allowance, but the exact billing cause
  was not confirmed. This candidate uses Venus-hosted Linux checks; the normal
  GitHub workflow remains enabled for future use.

## Live evidence at handoff

- Venus runtime remains at `df4e70d`; its checkout is clean and the backend is
  active. `/health` returned `status=ok` at `2026-11-13T00:31:33Z`.
- `/srv/ai` is mounted. The latest existing data archive is
  `kai-data-20261112-033435.tar.gz`; it is **not** a pre-deployment backup.
- The Gaming PC workload task is Running, but its installed monitor is still the
  old version (SHA-256
  `92338ACE798FF029AF0A61377BF46387AD14EF58B6DA0251AB82BDD16EBDCA8D`). The
  candidate monitor SHA-256 is
  `52C0120846F0B9357A45452D571617EF91544188DAD02AE1C11D29B3EA907DA0`.
- A fresh Venus request to the old PC `/status` endpoint timed out. Earlier
  responses reported GPU attribution unavailable. Ollama `/api/ps` reported zero
  resident models. No model was loaded or unloaded.
- The persisted live-camera control remains disabled. No camera frame was read.
- Two broad inbound `ollama.exe` rules are still enabled. The two specific
  Venus-scoped TCP/11434 rules are present. No firewall setting was changed.
- The PC installer elevation did not run: its preflight is clean, but the
  installed hash and task action remain unchanged. Codex’s automatic review
  blocked an embedded elevated PowerShell command; a normal elevation attempt
  made no change and no UAC prompt appeared in the desktop inventory.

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
7. `restrict-ollama-firewall.ps1` is a reviewed, reversible helper. Its
   non-mutating preflight passed on the PC. It backs up the two broad app rules,
   keeps the Venus-scoped port rules, disables only the reviewed broad rules,
   and supports restoring their prior state. **It has not been applied.**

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

## Required next release actions

Run from an **Administrator PowerShell** opened by the owner, from the candidate
worktree:

```powershell
Set-Location 'C:\Users\kaiwe\Documents\Codex\2026-10-05\cla\work\kai-gpu-sharing-local-gate-20261112'
.\deploy\windows\restrict-ollama-firewall.ps1 -PreflightOnly
.\deploy\windows\restrict-ollama-firewall.ps1
.\deploy\windows\install-kai-camera-workload.ps1 -ModelServerExclusiveToKai
```

The first command must pass before continuing. The firewall helper prints a
verified rollback file under `C:\ProgramData\Kai\firewall-backups`. Restore it
with:

```powershell
.\deploy\windows\restrict-ollama-firewall.ps1 -RollbackFile 'C:\ProgramData\Kai\firewall-backups\<printed-file>.json'
```

The installer separately backs up the installed monitor and Task Scheduler XML.
Use the rollback procedure in `docs/vision.md` if its post-install checks fail.
Afterward, verify several Venus requests are fresh and under the application’s
4.5-second limit; check that GPU, CPU, and RAM values are fresh; confirm the
Console does not mark unknown evidence as idle; keep camera observation off.

Then fast-forward the reviewed candidate to `main` only if the current main head
still matches the verified base and the local release gate is green. Run a fresh
verified `kai-backup.sh` data snapshot and a protected `.env` configuration
copy, confirm rollback to the previous main revision, and deploy only through
`~/kai/deploy.sh` with `KAI_SKIP_WARMUP=1` so deployment does not warm or load a
production model. The deploy script runs the complete suite on Venus’s installed
Python before restarting the backend. Verify health and the deployed SHA after
restart. The deployment and fresh backups remain pending.

## Prioritized next upgrades

| Priority | Work | State / acceptance |
|---|---|---|
| P0 | Finish this PC + Venus GPU-sharing release | Candidate is tested; Windows admin install and Venus `deploy.sh` gate/deploy are pending. |
| P1 | Validate actual GPU admission and Kai’s status answer | With camera still off and no model loaded, observe multiple fresh samples; verify below-threshold eligibility, threshold blocking in synthetic tests, freshness, and chat wording. |
| P1 | Keep Ollama network access scoped to Venus | The helper is prepared and preflighted; broad rules remain enabled until owner-run elevation. |
| P2 | Add reliable AMD VRAM-used telemetry | Current UI reports capacity when available and says usage is unsupported. Add a real supported source with measured validation; never estimate. |
| P2 | Add FPS only from a trustworthy, consented source | System-wide FPS has no safe generic source. Keep unavailable until a game/source is selected. |
| P2 | Repair Venus NVIDIA driver/library mismatch | Previously observed `nvidia-smi` mismatch; requires a separate maintenance window, backup, exact driver plan, and rollback. No driver changes made. |
| P2 | Restore GPT-SoVITS voice reliability and emotional prosody | Historical voice failures exist; container is running, but current service-level synthesis acceptance remains open. |
| P3 | Review camera quality and calibration | Camera stays disabled unless owner enables it; use approved local samples only and report measured results. |
| P3 | Improve full-body character motion | Inspect the deployed rig and motion transitions after this release; measure limb/contact/idle improvements in local preview, then require touchscreen acceptance. |
| P3 | Grow confirmed context and proactive check-ins | Extend existing memory/follow-up systems with confirmation, correction, forget, pause, quiet-hours, snooze, and dismiss controls. |

## Release boundary

No merge, PC installation, firewall mutation, Venus backup, or Venus deployment
has occurred. The Gaming PC remains on its original monitor and the camera
remains disabled. The local candidate and all prior dirty work remain intact.
