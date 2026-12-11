# Project State

## Current milestone

Milestone 5 — Local Ollama, multi-module verification, hunk review, and IEEE
evidence export (implemented and validated).

## Locked decisions

- Scanning and refactoring accept a source module alone; smell locations and
  symbols are inferred automatically. When a Test Module is supplied, Pytest
  runs in an isolated temporary directory with a timeout. Without tests, syntax,
  protected-symbol, and Gate B checks still apply and a passing result is
  returned as `Accepted` (or `Partial Accepted` when safe individual steps are
  skipped).
- Gate B requires no smell-rule count increases and strict targeted smell/debt
  reduction. Structural rules require non-increasing Max CC and MI. Defensive
  rules R1/R2/R5 may tolerate an MI dip of at most 5 points; by explicit user
  decision, one isolated R5 step may increase Max CC by at most 1 point.
- Frontend uses Vite, Tailwind CSS v4 through `@tailwindcss/vite`, and shadcn/ui
  configuration with `@/*` aliases in both TypeScript configs and Vite.
- Per-run evidence uses the canonical fields in `PAPER_DATA.md`. The initial
  sample is `checkout.py` + `test_checkout.py`; the loader discovers paired
  modules for future additions such as `cart.py` and `pricing.py`.
- UI is light-first with the agreed neutral palette, cobalt accent, Inter and
  JetBrains Mono; no gradients, glow, decorative icons, emojis, or banners.

## Milestone 1 — Runnable skeleton

- FastAPI serves `GET /health` with the Pydantic `HealthResponse` schema.
- CORS allows only the Vite origin `http://127.0.0.1:5174`.
- React renders the three workflow steps and checks backend health through the
  Vite development proxy.
- Ports 8011 (API) and 5174 (Vite) avoid unrelated listeners on 8000/5173.

## Milestone 2 — Baseline scanning and sample input

- `GET /api/samples` discovers `.py` modules paired with `test_<module>.py` in
  `backend/samples`, keeping the sample corpus extensible.
- `POST /api/scan` accepts either a sample ID or a source module and an optional
  paired test module. Invalid Python, unknown samples, malformed input, and
  scanner failures produce explicit HTTP errors.
- Ruff 0.17.6 runs on stdin with a fixed rule selection; Radon 6.0.1 provides
  Max CC, Maintainability Index, and SLOC. The custom AST detector reports
  float currency arithmetic, business magic numbers, deep nesting, and
  swallowed exceptions. Findings are sorted deterministically and deduplicated.
- `RADONFILESENCODING=UTF-8` is set and UTF-8 BOMs are handled explicitly.
  Compatibility was checked on Python 3.14.5; Radon's CLI and APIs completed
  CC, MI, and raw SLOC analysis without an AST deprecation crash.
- A baseline scan creates a unique immutable, process-memory snapshot containing
  the original source and optional test source with content hashes. New scans
  create new snapshots instead of changing previous ones. The store is not
  persistent across API restarts.
- The frontend Step 1 supports sample selection, `.py` upload or source paste,
  optional test upload or paste, scan submission, metrics/findings display,
  snapshot ID display, and explicit handling of API errors. Step 2 remains
  unavailable until Stage 3.
- Baseline scans are static and never execute submitted source or tests.

## Stage 2 audit results

- `backend/app/__init__.py` exists with the correct double-underscore filename
  and is intentionally empty.
- The checkout baseline remains 22 findings at 46 SLOC. The audit found no
  duplicate Ruff/custom-AST findings. Stable finding IDs distinguish separate
  literals on one line; `0` and `1` remain excluded, and `100` is excluded as a
  percent denominator while a business threshold of `100` remains actionable.
- The frontend test suite now has separate cases for API health, sample
  loading, baseline scan rendering, and API error presentation.

## Milestone 3 — Smell triage and stub candidate generation

- `POST /api/refactor/candidate` loads the immutable scan snapshot and rejects
  any selected or skipped finding ID not belonging to that snapshot. Duplicate
  or overlapping choices and invalid excluded symbol names are rejected.
- `backend/app/ai_stub.py` defines a provider Protocol and a deterministic stub
  boundary. The modes are `stub_good`, `stub_bad_regression`,
  `stub_bad_excluded`, and `stub_bad_metrics`; the latter three deliberately
  provide future Stage 4 gate-test inputs.
- The good stub currently implements selected deep-nesting extraction,
  selected magic-number naming, selected silent-exception fallback, and
  selected unused-argument removal. It does not convert float currency math;
  that finding remains in an unverified candidate unless a later provider
  implements it, and Stage 4 must reject any candidate that fails its gates.
- The provider receives only the baseline source, selected findings, skipped
  findings, excluded symbols, and run mode. The service returns that exact scope
  beside an `unverified` candidate. It does not execute candidate code or claim
  an Accepted verdict.
- Snapshots now retain immutable baseline metrics and findings in addition to
  source/test text and hashes, enabling exact snapshot-bound triage.
- The UI is split into `StepNav`, `InputPanel`, and `SmellTriage`. Step 2
  supports Fix/Skip choices, Select All, Skip All, High-Risk Only, a distinct
  Excluded Symbols list, stub mode selection, and candidate display. Stage 4
  verification is now available through the backend API. Step 3 diff review
  remains deferred to Stage 5.

## Milestone 4 — Deterministic refactoring and verification

- The backend uses LibCST 1.9.0 for source-preserving Tier 1 transforms. The
  requested wheel-only compatibility probe (`pip install --only-binary=:all:
  libcst`) succeeded in the Python 3.14.5 Windows environment, so no Rust
  compilation or stdlib token-edit fallback was needed.
- Canonical findings use R1-R8 and advisory A1-A2 IDs with explicit tiers and
  SQALE-style configured debt weights. R1-R7 are routed to deterministic
  transforms; R8 goes through the pluggable provider; advisory findings are
  never auto-mutated. The configured weights are project metadata, not
  empirical remediation-time measurements from the cited literature.
- `backend/app/deterministic_refactor.py` implements the R1-R7 transformations
  with LibCST and protects excluded names. Individual transformations are
  applied only when the target finding can be located and transformed safely.
- `backend/app/test_runner.py` writes the candidate module and supplied tests
  into a temporary directory, invokes Pytest with a 10-second timeout, and
  reports pass counts, rate, output, timeout status, exit code, and duration.
- `backend/app/verification.py` evaluates each selected Tier 1 finding first
  and then Tier 2 findings individually. A step is committed only after valid
  syntax, Excluded Symbols preservation, and Gate B targeted smell/debt
  reduction. If tests are supplied, a complete passing Test Module is required
  as well. Without tests, successful static checks yield `Accepted`.
  Defensive-hardening rules tolerate an MI decrease up to 5 points; a single
  R5 step also has an explicit 1-point Max CC allowance. All other smell-count
  and complexity invariants remain strict. A failed step rolls back only that
  step; earlier passing edits remain. If no step commits, the unchanged
  snapshot is returned as `Rolled Back`.
- `POST /api/refactor/verify` returns `Accepted`, `Partial Accepted`,
  or `Rolled Back`, per-smell audit entries, before/after
  CC/MI/SLOC/smell/debt metrics, optional Pytest details, excluded-symbol
  status, engine attribution, and duration.
- `PAPER_REFERENCES.md` records DOI-checked references and corrects informal or
  inaccurate labels. In particular, the SATE 2016 paper's published title is
  “Detecting Code Smells in Python Programs”; the RIdiom citation is an ICSE
  Companion paper from 2023. The literature is not presented as evidence of a
  zero-rollback guarantee.
- The frontend changes are limited to canonical rule metadata, tier/debt
  display, and disabled advisory auto-fix actions. No Stage 5 Diff & Verdict
  UI was added.

## Validation results

- Environment: Python 3.14.5, Node.js 26.3.0, npm 11.16.0.
- Compatibility: Ruff 0.17.6 and Radon 6.0.1 installed in `.venv`; CLI and
  programmatic Radon CC/MI/SLOC checks passed on UTF-8 source.
- Backend: `22 passed` with `python -m pytest -q`, including checkout baseline,
  triage scope, determinism, and all four stub modes.
- Ruff selected checks passed:
  `ruff check backend\app backend\tests --select E4,E7,E9,F,ARG`.
- Frontend: `9 passed` using Vitest 5.1.2, including separate Stage 2 audit
  cases and Step 1-to-Step 2 triage/candidate interactions; TypeScript check
  and Vite production build passed.
- Live API: Stage 2 sample and scan checks remain verified. Stage 3 generated a
  `stub_good` candidate with one selected finding, one skipped finding, and one
  excluded symbol; the response was `unverified` and retained
  `promo_campaign_id`.
- Live browser: loaded and scanned the checkout pair, navigated to Smell
  Triage, selected Fix/Skip scope, protected `promo_campaign_id`, and displayed
  the unverified candidate. The temporary validation servers were stopped.

### Stage 4 validation

- Backend: `45 passed` with `python -m pytest -q`.
- Ruff: `ruff check app tests` passed with no findings.
- Frontend: `10 passed` with Vitest; `npm run build` passed, including the
  TypeScript project build and Vite production bundle.
- Live API: `/api/scan` returned the 22-finding checkout baseline (Max CC 16,
  MI 45.491977048151824, SLOC 46). `/api/refactor/verify` returned `Accepted`
  for `stub_good` R8 (3/3 tests passed; Max CC 16→9; MI
  45.491977048151824→45.49256476383825), and `Rolled Back` for each of
  `stub_bad_regression`, `stub_bad_excluded`, and `stub_bad_metrics`. An
  incremental R4 + failing R8 request returned `Partial Accepted`, retaining
  the verified R4 edit. Exact live records and durations are in
  `PAPER_DATA.md`.
- Reference metadata was checked against Crossref DOI records. References with
  mismatched informal names were recorded under their actual published titles.

## Milestone 5 — Local AI, multi-module review, and evidence export

- `backend/app/ollama_provider.py` uses only Python stdlib HTTP support for
  `GET /api/tags` and deterministic JSON-schema `POST /api/chat`. The endpoint
  is configurable through `OLLAMA_BASE_URL`; chat generation is bounded to
  120 seconds, larger installed coding models are preferred, and verification
  allows one bounded repair retry for R8.
- `GET /api/ollama/status` reports service availability and installed tags.
  `/api/refactor/verify` supports `tier1_only`, `ollama_verified`, `raw_ollama`,
  and all four Stage 3 stub modes.
- `backend/samples/cart.py` and `pricing.py`, each with paired tests, extend the
  loader-discovered benchmark corpus to three modules. The existing
  `checkout.py` and `test_checkout.py` pair was frozen and hash-checked.
- `backend/app/diff_utils.py` creates stable stdlib unified-diff hunks and
  reconstructs the candidate from selected hunk IDs. `/api/refactor/reverify`
  reruns Gate A/B on that exact merged source.
- `backend/app/exports.py` returns verified source and canonical JSON/CSV
  evidence through `/api/export`. Verification records are process-local.
  Exported `selected_smells_fixed` is sourced from actual smell reductions,
  rather than treating every committed optimization as an eliminated smell.
- The frontend now has a Local AI status pill, approachable three-step
  navigation, verified fix controls, before/after metrics, per-fix audit, a
  structured hunk viewer, re-verification, and source/CSV/JSON exports.
- `README.md` documents install, run, live API, test, build, and audit commands.
  `PAPER_DATA.md` contains the live Stage 5 multi-module benchmark responses,
  run settings, the raw checkout timeout outcome, and hashes for the frozen
  checkout pair.

### Stage 5 validation

- Backend: `66 passed` with `python -m pytest -q`; Ruff `check app tests`
  passed.
- Frontend: `13 passed` with `npm test -- --run`; `npm run build` passed,
  including TypeScript; `npm audit` reported zero vulnerabilities.
- Ollama: live `/api/tags` and `/api/ollama/status` checks succeeded. Installed
  tags were `qwen2.5-coder:3b` and `qwen2.5-coder:7b`; the benchmark used
  `qwen2.5-coder:3b`.
- Live browser: loaded and scanned checkout (22 findings), verified an R8
  `stub_good` fix (3/3 tests passed; Max CC 16→9), removed one hunk, and
  observed Gate A roll back the failing customized candidate (0/3 tests).
- Live API: `/api/export` returned an accepted `checkout.py` source plus JSON
  and CSV with the exact 20-field evidence header. Detailed per-module and
  per-mode metrics are in `PAPER_DATA.md`.
- The multi-module run produced completed records for all four requested modes
  on cart and pricing, plus three completed checkout responses. Both the
  primary checkout `raw_ollama` request and one same-scope retry timed out at
  the provider limit and returned the explicit unavailable error; no result
  metrics were fabricated for those failed requests.

### Gate B false-rollback correction

- The pre-fix audit showed checkout R1/R2 and pricing R1/R2 rejected for small
  MI dips; pricing R7 also exposed new R1 findings when dispatch literals moved
  into a mapping. The analyzer now treats literal results in equivalent
  `.get()` dispatches consistently with the original equality ladder.
- Defensive rules require selected smell and total SQALE debt reduction, with
  bounded MI tolerance. A single R5 step has the explicitly approved 1-point
  Max CC allowance; all other steps retain the strict complexity ceiling.
- The `stub_good` checkout R8 candidate was tightened to remove all reported
  deep nesting instead of merely reducing its maximum CC.
- Validation after this correction: 70 backend tests passed, Ruff passed,
  13 frontend tests passed, and the production build passed. The refreshed
  qwen2.5-coder:3b multi-module benchmark is recorded in `PAPER_DATA.md`.
- The refreshed Tier 1/stub results now retain R1/R2 and pricing R7 wins:
  checkout is 22→6 smells, cart 10→1, and pricing 12→4. All successful
  benchmark candidates passed their paired tests. The checkout `raw_ollama`
  call returned HTTP 503 after timing out; no candidate metrics are claimed.
- Added `demo/all_smells_demo.py` and its paired test module outside the frozen
  sample corpus. Scan finds all ten canonical IDs (R1–R8, A1–A2); Tier 1 and
  qwen2.5-coder:3b verified runs both returned `Partial Accepted` with 4/4
  tests, preserving the excluded `future_loyalty_tag`.
- All six frozen sample/test SHA-256 values match the baseline values in
  `PAPER_DATA.md`. Demo tests passed (4); backend suite passed (70), Ruff
  passed, frontend tests passed (13), and production build passed.
- The local API is running at `http://127.0.0.1:8011` and Vite is serving
  `http://127.0.0.1:5174` for the user's live check.

## Run commands

Create and install backend dependencies from the project root:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements-dev.txt
```

Run backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8011
```

Run frontend in a second window:

```powershell
Set-Location D:\gitcodeboost\frontend
npm install
npm run dev
```

Run backend tests and selected lint:

```powershell
Set-Location D:\gitcodeboost\backend
..\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check app tests
```

Run frontend tests, production build, and audit:

```powershell
Set-Location D:\gitcodeboost\frontend
npm test -- --run
npm run build
npm audit
```

Live sample and scan:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/api/samples"
$body = @{ sample_id = "checkout" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8011/api/scan" -Method Post -ContentType "application/json" -Body $body
```

## Milestone status

Stage 5 is complete. No later milestone was started.
