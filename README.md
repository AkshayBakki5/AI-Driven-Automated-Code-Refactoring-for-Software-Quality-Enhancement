# Code Quality Workbench

A local-first Python refactoring workbench. It scans a module, lets a developer
choose and protect detected findings, then safely refactors the source without
requiring function names or a test file. Supplied tests are still run; otherwise,
syntax, protected-symbol, and quality gates verify each change. The UI offers
three steps: **Paste**, **Review**, and **Result**.

## Requirements

- Python 3.14.5 and the backend dependencies in `backend\requirements-dev.txt`
- Node.js and npm for the React 19/Vite frontend
- A local Ollama installation for the **LLM** mode; **Offline (LibCST)** works
  without Ollama

The Ollama service URL defaults to `http://127.0.0.1:11434` and can be changed
with `OLLAMA_BASE_URL`. At least one local model is required for AI modes. The
status endpoint prefers the largest installed coding model, such as
`qwen2.5-coder:7b` over `qwen2.5-coder:3b`.

## Install

From the project root in Windows PowerShell:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements-dev.txt
```

In another PowerShell window:

```powershell
Set-Location D:\gitcodeboost\frontend
npm install
```

For Ollama, install/start the local service and pull a model if needed:

```powershell
ollama pull qwen2.5-coder:7b
Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags"
```

To use a non-default Ollama endpoint, set the variable in the backend's
PowerShell window before starting the API:

```powershell
$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
```

## Run the application

Start the backend from the project root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8011
```

Start the frontend in a second window:

```powershell
Set-Location D:\gitcodeboost\frontend
npm run dev -- --port 5174
```

Open [http://127.0.0.1:5174](http://127.0.0.1:5174). Paste or upload one
Python file; the scanner discovers smell locations automatically. No function
or class names, sample selection, or test file are needed. Scanning never
executes uploaded source. If tests are supplied through the API, passing Pytest
is also required; with no test source, syntax, protected-symbol, and Gate B
checks still run and successful changes are `Accepted`.

The backend test corpus remains in `backend\samples` and is not shown in the UI:

- `checkout.py` + `test_checkout.py` — frozen Stage 2 baseline
- `cart.py` + `test_cart.py`
- `pricing.py` + `test_pricing.py`

Together, the samples exercise canonical rules R1–R8 and advisory warnings
A1–A2. Advisory findings are shown but never automatically edited. A developer
can separately select findings to fix, skip findings, and protect symbol names.

## UI verification modes

- **LLM** — `ollama_verified`; scoped local Ollama for R8 with deterministic
  LibCST transformations for R1–R7.
- **Offline (LibCST)** — `tier1_only`; deterministic R1–R7 transformations with
  no LLM calls.

Each individual change is checked for valid Python, protected-symbol
preservation, non-increasing smell counts, and reduced targeted smell debt.
When a test module is supplied, its complete passing Pytest run is also
required. Without tests, these static gates still apply and successful changes
are `Accepted`. Structural rules must not regress Max CC or MI.
Defensive rules R1/R2/R5 allow up to a 5-point MI dip; a single R5 step may
increase Max CC by at most one point. These are explicit Gate B exceptions,
not claims of runtime speed improvement. A failed per-finding change is skipped
without discarding earlier passing changes. Step 3 displays the result and
structured diff.

`GET /api/ollama/status` reports the local service and installed model tags.
Ollama chat requests use a 120-second timeout; verified R8 has one bounded
repair retry.
The verification, re-verification, and export APIs are:

- `POST /api/refactor/verify`
- `POST /api/refactor/reverify`
- `POST /api/export`

The API also exposes `GET /api/samples`, `POST /api/scan`, and the earlier
unverified-candidate endpoint `POST /api/refactor/candidate`. Snapshots and
verification export records are process-local and are lost when the backend
restarts.

## Tests, lint, build, and dependency audit

From PowerShell:

```powershell
Set-Location D:\gitcodeboost\backend
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\ruff.exe check app tests

Set-Location D:\gitcodeboost\frontend
npm test -- --run
npm run build
npm audit
```

## Live API checks

With the backend running, a single source file can be scanned and verified
without attaching tests:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/health"
Invoke-RestMethod -Uri "http://127.0.0.1:8011/api/ollama/status"

$body = @{
    module_name = "code.py"
    source_code = "def total(value):`n    return value + 42`n"
} | ConvertTo-Json
$scan = Invoke-RestMethod -Uri "http://127.0.0.1:8011/api/scan" `
    -Method Post -ContentType "application/json" -Body $body
$r1 = $scan.findings | Where-Object { $_.rule_id -eq "R1" } | Select-Object -First 1
$verifyBody = @{
    snapshot_id = $scan.snapshot_id
    selected_smell_ids = @($r1.finding_id)
    skipped_smell_ids = @()
    excluded_symbols = @()
    run_mode = "tier1_only"
} | ConvertTo-Json
$verified = Invoke-RestMethod -Uri "http://127.0.0.1:8011/api/refactor/verify" `
    -Method Post -ContentType "application/json" -Body $verifyBody
$verified | ConvertTo-Json -Depth 8
```

For an interactive check, paste or upload a Python file, click **Verify code**,
choose **LLM** or **Offline (LibCST)**, and click **Refactor**. The result page
shows the verdict, quality metrics, and source diff; download the refactored
`.py` file there.

## Benchmark evidence and scope

`PAPER_DATA.md` contains the baseline measurements and the measured per-module
run records. `PAPER_REFERENCES.md` lists the literature references used to
motivate the rule catalog and architecture. Configured SQALE-style weights are
project estimates, not measured repair-time observations. Results are limited
to the supplied corpus and its paired tests; they do not establish a
population-level rollback rate or a general correctness guarantee.
