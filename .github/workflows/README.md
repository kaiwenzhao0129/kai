# CI

Three jobs, on every pull request and every push to `main`.

| Job | What it protects |
|---|---|
| `lint` | `ruff check` and `ruff format --check` |
| `test` | the suite on **each** Python version `pyproject` claims to support |
| `desktop` | the Qt tests, headless, with the `desktop` extra installed |

## Why the matrix

`requires-python = ">=3.12"`. A version declared as supported but never run is
a guess, so the matrix runs all of them. If one fails, either the code is fixed
or the claim is corrected — but the two do not silently disagree.

## Why a separate desktop job

PySide6 is ~80 MB and needs system libraries. Keeping it out of the main `test`
job means the common case stays fast, and it proves the assertion made in
`pyproject.toml`: **the backend must remain installable without a display.**

If `test` passes and `desktop` fails, the failure is in the UI. If `desktop`
passes and `test` fails, something in the core broke. That separation is worth
the extra job.

## Running the same checks locally

```bash
ruff check . && ruff format --check . && pytest -q
```
