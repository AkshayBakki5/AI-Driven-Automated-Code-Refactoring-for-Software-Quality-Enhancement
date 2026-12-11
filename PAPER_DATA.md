# IEEE Paper Evidence Data

This file is the human-readable index for reproducible run records. Baseline-only
observations are separated from refactoring experiments; an absent after-value
must never be treated as zero.

## Canonical run record

Every JSON/CSV export row captures one module and one run using these fields:

```text
module_name,run_mode,smells_before,smells_after,selected_smells_fixed,excluded_symbols_preserved,max_cc_before,max_cc_after,mi_before,mi_after,sloc_before,sloc_after,test_pass_rate,verdict,rollback_reason,duration_ms,sqale_debt_before,sqale_debt_after,engine_attribution,model_used
```

`run_mode` distinguishes deterministic, stub, and local-model comparisons:
`tier1_only`, `stub_good`, `stub_bad_regression`, `stub_bad_excluded`,
`stub_bad_metrics`, `raw_ollama`, and `ollama_verified`. Each record identifies
one module and one run. `sqale_debt_before` and `sqale_debt_after` are sums of
configured rule weights, not empirical time measurements.

The benchmark corpus contains `checkout.py` + `test_checkout.py`, `cart.py` +
`test_cart.py`, and `pricing.py` + `test_pricing.py`. Each module is recorded as
a separate run. Unit tests exercise modes but do not constitute experiment
runs or verified results.

## Locked IEEE paper mapping

This is the planned destination for evidence, not a claim that results already exist.

| Paper element | Planned evidence |
|---|---|
| Section I — Introduction | Motivation and research questions; no run data. |
| Section II — Related Work | Related tools and prior work; no run data. |
| Section III — Method and System | Workflow, detectors, run modes, and verification-gate definitions. |
| Section IV — Experimental Setup | Module corpus, run modes, test protocol, and metric definitions. |
| Section V — Results and Discussion | Comparisons, outcomes, regressions, and limitations derived from run records. |
| Section VI — Conclusion | Findings and limitations supported by the recorded evidence. |
| Table I | E-commerce module and test-corpus inventory (`module_name`). |
| Table II | Smell rule inventory and targeted/high-risk classification. |
| Table III | Per-module baseline smell and Radon/SLOC measurements (`*_before`). |
| Table IV | Run modes and experimental configuration (`run_mode`). |
| Table V | Test outcomes and pass rate (`test_pass_rate`). |
| Table VI | Before/after quality metrics (`max_cc_*`, `mi_*`, `sloc_*`). |
| Table VII | Triage effectiveness and intent preservation (`selected_smells_fixed`, `excluded_symbols_preserved`). |
| Table VIII | Verdict and rollback analysis (`verdict`, `rollback_reason`, `duration_ms`). |
| Figure 1 | Application workflow and two verification gates. |
| Figure 2 | Per-module smell counts before and after refactoring. |
| Figure 3 | Before/after Max CC and Maintainability Index comparisons. |
| Figure 4 | Run verdicts, rollback reasons, and test outcomes by run mode. |

## Verified Stage 2 baseline

The following is baseline-only evidence from the static scan of the built-in
checkout sample. It is not a refactoring experiment: no candidate was produced,
no smells were marked fixed, and there are no after-metrics or rollback result.
The source and test modules were paired by the sample loader. The baseline
metrics were independently asserted by the scan API test. The sample behavior
suite passed all 3 of its 3 tests (pass rate 1.0); the scan endpoint itself did
not execute that test suite.

The Stage 2 audit found no duplicated checkout finding across Ruff and the
custom AST detector. Stable finding IDs distinguish different literals
reported on the same line. The AST magic-number rule already excluded `0` and
`1`; it now also excludes `100` when used as a conventional percentage
denominator while retaining the VIP minimum-subtotal threshold of `100` as an
actionable business rule. The findings remain 22; the rule now describes the
distinct literal on a shared line instead of collapsing it.

| Field | Verified value |
|---|---|
| `module_name` | `checkout.py` |
| `run_mode` | `baseline_scan` |
| `smells_before` | 22 |
| `smells_after` | Not applicable — no refactoring |
| `selected_smells_fixed` | Not applicable — triage is Stage 3 |
| `excluded_symbols_preserved` | Not applicable — triage is Stage 3 |
| `max_cc_before` | 16 |
| `max_cc_after` | Not applicable — no refactoring |
| `mi_before` | 45.491977048151824 |
| `mi_after` | Not applicable — no refactoring |
| `sloc_before` | 46 |
| `sloc_after` | Not applicable — no refactoring |
| `test_pass_rate` | 1.0 for the 3-test sample suite; this is a separate local test run |
| `verdict` | `baseline_only` |
| `rollback_reason` | Not applicable — no candidate or verification gate |
| `duration_ms` | Not measured |

This row is a human-readable baseline record, not a JSON/CSV experiment export.
Stage 5 adds machine-readable per-verification exports using the canonical
schema listed above.

## Stage 4 verification evidence

The following records are from live HTTP requests to the local FastAPI server
using the built-in `checkout.py` and its paired three-test module. Each request
used one immutable baseline scan snapshot. The `stub_good` experiment selected
only R8 and protected `promo_campaign_id`; the negative-mode runs selected only
R8 except for the final incremental run, which selected R4 and R8. Per-step
audit details are returned by the verification endpoint; the rows below retain
the canonical paper fields and the resulting commit set.

The `stub_bad_excluded` mutation was rejected by the Excluded Symbols check
before Pytest ran, so `test_pass_rate` is `null`, not zero. The `stub_bad_metrics`
candidate passed all three tests but was rejected by Gate B. The incremental
run retained the independently verified R4 edit and rolled back only its
failing R8 step. For each `Rolled Back` result, after-metrics describe the
unchanged baseline source. For `Partial Accepted`, they describe the retained
R4 edit. `excluded_symbols_preserved` describes the source actually returned by
the endpoint; after a full rollback that is the unchanged baseline. The audit
log separately records that the rejected `stub_bad_excluded` intermediate
candidate violated Gate A.

```json
[
  {
    "module_name": "checkout.py",
    "run_mode": "stub_good",
    "smells_before": 22,
    "smells_after": 21,
    "selected_smells_fixed": ["R8"],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 9,
    "mi_before": 45.491977048151824,
    "mi_after": 45.49256476383825,
    "sloc_before": 46,
    "sloc_after": 49,
    "test_pass_rate": 1.0,
    "verdict": "Accepted",
    "rollback_reason": null,
    "duration_ms": 1144
  },
  {
    "module_name": "checkout.py",
    "run_mode": "stub_bad_regression",
    "smells_before": 22,
    "smells_after": 22,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 16,
    "mi_before": 45.491977048151824,
    "mi_after": 45.491977048151824,
    "sloc_before": 46,
    "sloc_after": 46,
    "test_pass_rate": 0.0,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate A failed: the complete Test Module did not pass (0/3 tests passed).",
    "duration_ms": 1143
  },
  {
    "module_name": "checkout.py",
    "run_mode": "stub_bad_excluded",
    "smells_before": 22,
    "smells_after": 22,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 16,
    "mi_before": 45.491977048151824,
    "mi_after": 45.491977048151824,
    "sloc_before": 46,
    "sloc_after": 46,
    "test_pass_rate": null,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate A failed: one or more Excluded Symbols changed.",
    "duration_ms": 60
  },
  {
    "module_name": "checkout.py",
    "run_mode": "stub_bad_metrics",
    "smells_before": 22,
    "smells_after": 22,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 16,
    "mi_before": 45.491977048151824,
    "mi_after": 45.491977048151824,
    "sloc_before": 46,
    "sloc_after": 46,
    "test_pass_rate": 1.0,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate B failed: the selected smell remains and no Radon metric strictly improved.",
    "duration_ms": 1182
  },
  {
    "module_name": "checkout.py",
    "run_mode": "stub_bad_regression",
    "smells_before": 22,
    "smells_after": 21,
    "selected_smells_fixed": ["R4"],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 16,
    "mi_before": 45.491977048151824,
    "mi_after": 45.491977048151824,
    "sloc_before": 46,
    "sloc_after": 45,
    "test_pass_rate": 0.0,
    "verdict": "Partial Accepted",
    "rollback_reason": "One or more selected transformations were rolled back; verified edits were retained.",
    "duration_ms": 2308
  }
]
```

These are deterministic stub-engine verification experiments, not raw Ollama
comparisons. The accepted run reduced the finding count by one, removed 15
configured debt minutes, lowered Max CC from 16 to 9, increased MI slightly,
and passed all three tests. The R8 extraction increased SLOC from 46 to 49;
SLOC is reported, not used as a Gate B acceptance metric. Negative-mode rows
demonstrate the exercised rollback branches, rather than estimating a
population-level rollback rate.

## Historical Stage 5 live multi-module benchmark (pre-Gate-B fix)

The following verification records were produced through live HTTP requests to
the local API. Each run started from a newly created immutable baseline
snapshot; samples were not edited to influence the results. For each module,
the request selected every `auto_fixable` non-advisory finding and placed
advisory findings in the skipped scope. The protected names were
`abandoned_cart_token` for cart, `promo_campaign_id` for checkout, and
`card_number` plus `email` for pricing. The installed model tags at run time
were `qwen2.5-coder:3b` and `qwen2.5-coder:7b`; the selected tag for both Ollama
modes was `qwen2.5-coder:3b`.

The baseline scan observations were: cart.py, 10 findings, Max CC 3, MI
62.12939468007964, 26 SLOC, and 70 configured debt minutes; checkout.py, 22
findings, Max CC 16, MI 45.491977048151824, 46 SLOC, and 215 debt minutes;
pricing.py, 12 findings, Max CC 8, MI 49.75882510177202, 36 SLOC, and 130 debt
minutes. Every completed candidate-test run used the isolated Pytest runner
and its 10-second timeout.

The records below use the canonical JSON/CSV export schema. `selected_smells_fixed`
lists findings actually eliminated; a committed step may still be useful when
Gate B accepted a strict Radon improvement even though that particular rule
remains detectable. Per-finding `committed`/`skipped_rolled_back` details are
available in each verification response's audit log. For an incremental
pipeline, `test_pass_rate` is the latest attempted step's test summary, while
the audit log and `rollback_reason` retain the per-step decision context.

```json
[
  {
    "module_name": "cart.py",
    "run_mode": "tier1_only",
    "smells_before": 10,
    "smells_after": 4,
    "selected_smells_fixed": ["R3", "R4", "R6"],
    "excluded_symbols_preserved": true,
    "max_cc_before": 3,
    "max_cc_after": 3,
    "mi_before": 62.12939468007964,
    "mi_after": 66.25651014948835,
    "sloc_before": 26,
    "sloc_after": 22,
    "test_pass_rate": 1.0,
    "verdict": "Partial Accepted",
    "rollback_reason": "One or more selected transformations were rolled back; verified edits were retained.",
    "duration_ms": 8929,
    "sqale_debt_before": 70,
    "sqale_debt_after": 40,
    "engine_attribution": "tier1_deterministic",
    "model_used": null
  },
  {
    "module_name": "cart.py",
    "run_mode": "stub_good",
    "smells_before": 10,
    "smells_after": 4,
    "selected_smells_fixed": ["R3", "R4", "R6"],
    "excluded_symbols_preserved": true,
    "max_cc_before": 3,
    "max_cc_after": 3,
    "mi_before": 62.12939468007964,
    "mi_after": 66.25651014948835,
    "sloc_before": 26,
    "sloc_after": 22,
    "test_pass_rate": 1.0,
    "verdict": "Partial Accepted",
    "rollback_reason": "One or more selected transformations were rolled back; verified edits were retained.",
    "duration_ms": 8840,
    "sqale_debt_before": 70,
    "sqale_debt_after": 40,
    "engine_attribution": "tier1_deterministic",
    "model_used": null
  },
  {
    "module_name": "cart.py",
    "run_mode": "raw_ollama",
    "smells_before": 10,
    "smells_after": 6,
    "selected_smells_fixed": ["R1", "R3", "R6"],
    "excluded_symbols_preserved": true,
    "max_cc_before": 3,
    "max_cc_after": 3,
    "mi_before": 62.12939468007964,
    "mi_after": 62.12939468007964,
    "sloc_before": 26,
    "sloc_after": 26,
    "test_pass_rate": 1.0,
    "verdict": "Partial Accepted",
    "rollback_reason": "Some selected findings were not eliminated in the accepted single-shot candidate.",
    "duration_ms": 7502,
    "sqale_debt_before": 70,
    "sqale_debt_after": 40,
    "engine_attribution": "raw_ollama",
    "model_used": "qwen2.5-coder:3b"
  },
  {
    "module_name": "cart.py",
    "run_mode": "ollama_verified",
    "smells_before": 10,
    "smells_after": 4,
    "selected_smells_fixed": ["R3", "R4", "R6"],
    "excluded_symbols_preserved": true,
    "max_cc_before": 3,
    "max_cc_after": 3,
    "mi_before": 62.12939468007964,
    "mi_after": 66.25651014948835,
    "sloc_before": 26,
    "sloc_after": 22,
    "test_pass_rate": 1.0,
    "verdict": "Partial Accepted",
    "rollback_reason": "One or more selected transformations were rolled back; verified edits were retained.",
    "duration_ms": 9198,
    "sqale_debt_before": 70,
    "sqale_debt_after": 40,
    "engine_attribution": "tier1_deterministic",
    "model_used": null
  },
  {
    "module_name": "checkout.py",
    "run_mode": "tier1_only",
    "smells_before": 22,
    "smells_after": 22,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 16,
    "mi_before": 45.491977048151824,
    "mi_after": 45.491977048151824,
    "sloc_before": 46,
    "sloc_after": 46,
    "test_pass_rate": 1.0,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate B failed: Maintainability Index decreased.",
    "duration_ms": 13519,
    "sqale_debt_before": 215,
    "sqale_debt_after": 215,
    "engine_attribution": "none",
    "model_used": null
  },
  {
    "module_name": "checkout.py",
    "run_mode": "stub_good",
    "smells_before": 22,
    "smells_after": 21,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 9,
    "mi_before": 45.491977048151824,
    "mi_after": 45.49256476383825,
    "sloc_before": 46,
    "sloc_after": 49,
    "test_pass_rate": 1.0,
    "verdict": "Partial Accepted",
    "rollback_reason": "One or more selected transformations were rolled back; verified edits were retained.",
    "duration_ms": 13383,
    "sqale_debt_before": 215,
    "sqale_debt_after": 200,
    "engine_attribution": "tier2_scoped_ai",
    "model_used": null
  },
  {
    "module_name": "checkout.py",
    "run_mode": "ollama_verified",
    "smells_before": 22,
    "smells_after": 22,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 16,
    "max_cc_after": 16,
    "mi_before": 45.491977048151824,
    "mi_after": 45.491977048151824,
    "sloc_before": 46,
    "sloc_after": 46,
    "test_pass_rate": 1.0,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate B failed: Maintainability Index decreased.",
    "duration_ms": 31766,
    "sqale_debt_before": 215,
    "sqale_debt_after": 215,
    "engine_attribution": "none",
    "model_used": "qwen2.5-coder:3b"
  },
  {
    "module_name": "pricing.py",
    "run_mode": "tier1_only",
    "smells_before": 12,
    "smells_after": 12,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 8,
    "max_cc_after": 8,
    "mi_before": 49.75882510177202,
    "mi_after": 49.75882510177202,
    "sloc_before": 36,
    "sloc_after": 36,
    "test_pass_rate": 1.0,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate B failed: Maintainability Index decreased.",
    "duration_ms": 6232,
    "sqale_debt_before": 130,
    "sqale_debt_after": 130,
    "engine_attribution": "none",
    "model_used": null
  },
  {
    "module_name": "pricing.py",
    "run_mode": "stub_good",
    "smells_before": 12,
    "smells_after": 12,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 8,
    "max_cc_after": 8,
    "mi_before": 49.75882510177202,
    "mi_after": 49.75882510177202,
    "sloc_before": 36,
    "sloc_after": 36,
    "test_pass_rate": 1.0,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate B failed: Maintainability Index decreased.",
    "duration_ms": 6328,
    "sqale_debt_before": 130,
    "sqale_debt_after": 130,
    "engine_attribution": "none",
    "model_used": null
  },
  {
    "module_name": "pricing.py",
    "run_mode": "raw_ollama",
    "smells_before": 12,
    "smells_after": 7,
    "selected_smells_fixed": ["R1", "R2", "R7"],
    "excluded_symbols_preserved": true,
    "max_cc_before": 8,
    "max_cc_after": 8,
    "mi_before": 49.75882510177202,
    "mi_after": 59.6571492467482,
    "sloc_before": 36,
    "sloc_after": 36,
    "test_pass_rate": 1.0,
    "verdict": "Partial Accepted",
    "rollback_reason": "Some selected findings were not eliminated in the accepted single-shot candidate.",
    "duration_ms": 10985,
    "sqale_debt_before": 130,
    "sqale_debt_after": 80,
    "engine_attribution": "raw_ollama",
    "model_used": "qwen2.5-coder:3b"
  },
  {
    "module_name": "pricing.py",
    "run_mode": "ollama_verified",
    "smells_before": 12,
    "smells_after": 12,
    "selected_smells_fixed": [],
    "excluded_symbols_preserved": true,
    "max_cc_before": 8,
    "max_cc_after": 8,
    "mi_before": 49.75882510177202,
    "mi_after": 49.75882510177202,
    "sloc_before": 36,
    "sloc_after": 36,
    "test_pass_rate": 0.3333333333333333,
    "verdict": "Rolled Back",
    "rollback_reason": "Gate B failed: Maintainability Index decreased.",
    "duration_ms": 26820,
    "sqale_debt_before": 130,
    "sqale_debt_after": 130,
    "engine_attribution": "none",
    "model_used": "qwen2.5-coder:3b"
  }
]
```

The checkout `raw_ollama` request returned an HTTP 503 with
`Could not reach local Ollama while generating the refactor. Details: timed
out`. One same-scope/same-model retry also returned the same timeout. Neither
request produced a verification response or candidate, so no metrics or
`duration_ms` are fabricated for them. The 60-second timeout is the provider's
configured chat timeout. This is a recorded failure outcome, not a successful
benchmark row.

The frozen checkout pair was not edited during implementation or benchmarking.
Its final SHA-256 values were:

| File | SHA-256 |
|---|---|
| `backend/samples/checkout.py` | `4ECC2F663D482B63FEA2F75C4BCAE79E5A7DD2C195E6D00CD515988472E1309C` |
| `backend/samples/test_checkout.py` | `4204C29490DCF68C3FB0D59623C390AED9E7D66F454EDFCB253D674EFCB2D952` |

## Reproduction status

The Stage 5 scan, completed verification responses, hunk re-verification, and
source/JSON/CSV export were exercised against the live local API. The browser
flow loaded and scanned checkout, applied an R8 stub fix with 3/3 tests passing,
then removed one diff hunk and observed a full rollback when the customized
candidate failed all three tests. Automated tests cover provider HTTP behavior,
the repair retry, all run-mode routing, corpus rule coverage, deterministic
transforms, re-verification, export schema, and rollback paths.

## Gate B false-rollback correction — pre-fix diagnostics

The following diagnostics were captured before changing Gate B. The API audit
schema at that point contained `rule_id`, `status`, and `reason`; it did not
include per-step metric fields. Per-step candidate metrics below were therefore
reconstructed by applying the same deterministic transform and Gate B
analysis. A full rollback returned the unchanged baseline metrics shown here.

| Module / mode | Exact audit summary | Test result | Returned before/after CC, MI, SLOC, smells, debt |
|---|---|---:|---|
| checkout / `tier1_only` | R1 ×10: `skipped_rolled_back`, `Gate B failed: Maintainability Index decreased.`; R2 ×1: same; R4 ×1: `The finding's symbol is excluded.`; R8 ×1: `Tier 1-only mode intentionally skips Tier 2 AI refactoring.` | 3/3 | 16/45.491977/46/22/215 → unchanged |
| checkout / `ollama_verified` | R1 ×10 and R2 ×1: `skipped_rolled_back`, `Gate B failed: Maintainability Index decreased.`; R4 ×1: excluded; R8 ×1: `Gate A failed: one or more Excluded Symbols changed.` | 3/3 | 16/45.491977/46/22/215 → unchanged |
| pricing / `tier1_only` | R1 ×4 and R2 ×1: `skipped_rolled_back`, `Gate B failed: Maintainability Index decreased.`; R7 ×1: `Gate B failed: one or more smell counts increased.`; R8 ×1: tier1-only skip | 3/3 | 8/49.758825/36/12/130 → unchanged |
| pricing / `ollama_verified` | R1 ×4 and R2 ×1: MI-decrease rejection; R7 ×1: smell-count-increase rejection; R8 ×1: `Gate A failed: the complete Test Module did not pass (1/3 tests passed).` | 1/3 on attempted R8 | 8/49.758825/36/12/130 → unchanged |

Deterministic step-level metrics for the rejected candidates:

| Module / rule | Candidate metrics (CC / MI / SLOC / smells / debt) | Diagnosis |
|---|---|---|
| checkout R1, lines 18, 20, 23, 40 | 16 / 45.245893 / 47 / 21 / 210 | Target R1 and debt decreased; MI fell only about 0.25. |
| checkout R1, line 22 | 16 / 45.223517 / 47 / 21 / 210 | Same defensive-rule MI trap. |
| checkout R1, lines 32, 34, 37, 42, 44 | 16 / 45.245893 / 47 / 20–21 / 195–210 | Target/debt decreased; MI fell only about 0.25. |
| checkout R2, line 24 | 16 / 45.245893 / 47 / 21 / 200 | Fallback tests passed; the warning edit reduced R2 debt by 15. |
| pricing R1, lines 22, 23 | 8 / 49.476008 / 37 / 11 / 125 | Target R1/debt decreased; MI fell about 0.28. |
| pricing R1, lines 28, 33 | 8 / 49.476008 / 37 / 10 / 110 | Target/debt decreased; MI fell about 0.28. |
| pricing R2, line 24 | 8 / 49.476008 / 37 / 11 / 115 | Fallback tests passed; the warning edit reduced R2 debt by 15. |
| pricing R7, line 9 | 8 / 51.939602 / 31 / 14 / 135 | The transform removed R7 but the three numeric mapping values became new R1 findings; total smells and debt rose. |

The R7 detector was corrected to treat literal values in the generated
dictionary `.get()` dispatch like the equivalent original equality ladder.
The R1/R2 MI declines led to the bounded defensive-rule MI tolerance. Ollama
R8 failures occurred at Gate A, so Gate B metrics were not evaluated for those
AI candidates.

## Refreshed 3-module benchmark after Gate B correction

These are fresh runs after the defensive-rule MI tolerance, R7 dispatch-literal
classification fix, and the explicit one-point Max CC allowance for a single
R5 step. All 12 requests selected every auto-fixable non-advisory finding and
skipped advisory-only findings. Excluded symbols were `abandoned_cart_token`
(cart), `promo_campaign_id` (checkout), and `card_number` plus `email`
(pricing). The selected Ollama tag for raw/refactor AI calls was
`qwen2.5-coder:3b`; the sweep intentionally did not use 7b. Each successful
response passed 100% of its paired tests. `stub_good` uses the deterministic
Tier 1 pipeline here. `ollama_verified` on cart did not invoke Ollama because
the cart module has no R8 finding.

| Module | Mode | Smells | Fixed | Max CC | MI | SLOC | Tests | Verdict | SQALE debt min | Duration ms | Model |
|---|---|---:|---|---|---|---|---|---|---:|---:|---|
| cart.py | tier1_only | 10→1 | R1, R3, R4, R5, R6 | 3→4 | 62.129395→62.606309 | 26→25 | 2/2 | Partial Accepted | 70→5 | 9384 | — |
| cart.py | stub_good | 10→1 | R1, R3, R4, R5, R6 | 3→4 | 62.129395→62.606309 | 26→25 | 2/2 | Partial Accepted | 70→5 | 10303 | — |
| cart.py | raw_ollama | 10→6 | R1, R3, R6 | 3→3 | 62.129395→62.129395 | 26→26 | 2/2 | Partial Accepted | 70→40 | 8309 | qwen2.5-coder:3b |
| cart.py | ollama_verified | 10→1 | R1, R3, R4, R5, R6 | 3→4 | 62.129395→62.606309 | 26→25 | 2/2 | Partial Accepted | 70→5 | 8147 | Not invoked |
| checkout.py | tier1_only | 22→6 | R1, R2 | 16→16 | 45.491977→43.061067 | 46→57 | 3/3 | Partial Accepted | 215→75 | 12572 | — |
| checkout.py | stub_good | 22→6 | R1, R2 | 16→16 | 45.491977→43.061067 | 46→57 | 3/3 | Partial Accepted | 215→75 | 12836 | — |
| checkout.py | raw_ollama | — | — | — | — | — | — | HTTP 503 | — | — | qwen2.5-coder:3b |
| checkout.py | ollama_verified | 22→6 | R1, R2 | 16→16 | 45.491977→43.061067 | 46→57 | 3/3 | Partial Accepted | 215→75 | 41542 | qwen2.5-coder:3b |
| pricing.py | tier1_only | 12→4 | R1, R2, R7 | 8→8 | 49.758825→50.432674 | 36→36 | 3/3 | Partial Accepted | 130→55 | 9257 | — |
| pricing.py | stub_good | 12→4 | R1, R2, R7 | 8→8 | 49.758825→50.432674 | 36→36 | 3/3 | Partial Accepted | 130→55 | 7108 | — |
| pricing.py | raw_ollama | 12→7 | R1, R2, R7 | 8→8 | 49.758825→59.657149 | 36→36 | 3/3 | Partial Accepted | 130→80 | 11749 | qwen2.5-coder:3b |
| pricing.py | ollama_verified | 12→4 | R1, R2, R7 | 8→8 | 49.758825→50.432674 | 36→36 | 3/3 | Partial Accepted | 130→55 | 26619 | qwen2.5-coder:3b |

The checkout `raw_ollama` request returned HTTP 503 with
`Could not reach local Ollama while generating the refactor. Details: timed
out`. It produced no verified candidate or Pytest summary; its metric cells
are intentionally blank. In the successful checkout `ollama_verified` run,
the Tier 1 R1/R2 improvements remained committed while the AI R8 step was
skipped because its candidate changed protected `promo_campaign_id`. For
pricing, both AI runs retained R1/R2/R7; the scoped R8 candidate was skipped
for the same excluded-symbol check. These are actual outcomes, not repaired
or filtered benchmark data.

For cart, the R5 step increased Max CC from 3 to 4, within the explicitly
approved one-point R5-only exception. Its MI increased, tests passed, and the
targeted R5 smell and SQALE debt were eliminated. For checkout, MI falls by
2.431 points during the accepted defensive changes, within the 5-point
tolerance; Max CC did not increase. For pricing, R1/R2 now commit despite the
small per-step MI change, and the R7 refactor no longer introduces additional
R1 findings.

The separate `demo/` pair was scanned and verified. Findings covered all
canonical IDs R1–R8 and A1–A2 (18 total findings). Tier 1-only returned
`Partial Accepted`, committed R1–R7, skipped protected
`future_loyalty_tag` and Tier 2 R8, passed 4/4 tests, and reduced the count
18→3. `ollama_verified` with qwen2.5-coder:3b also returned `Partial
Accepted`, passed 4/4 tests, preserved the protected symbol, and kept the
verified Tier 1 edits; the R8 candidate did not eliminate that smell and was
skipped. Baseline demo tests pass 4/4.

SHA-256 hashes of all six frozen sample/test files were rechecked after the
benchmark and remained:

| File | SHA-256 |
|---|---|
| `backend/samples/checkout.py` | `4ECC2F663D482B63FEA2F75C4BCAE79E5A7DD2C195E6D00CD515988472E1309C` |
| `backend/samples/test_checkout.py` | `4204C29490DCF68C3FB0D59623C390AED9E7D66F454EDFCB253D674EFCB2D952` |
| `backend/samples/cart.py` | `9DD2C91F29D7EBAFA18A58DED5B4D775B750E40CF41BC0071ABB7B3959983BA0` |
| `backend/samples/test_cart.py` | `B20E45EB0F3937C7A1B9ADB41B3967E04A6CE52E35365F5333545EE2C8F1227D` |
| `backend/samples/pricing.py` | `0EF6560B80FD5493BAD86D1C72D02437CBCD6824F73F4F93F67F8CC26C3C43DC` |
| `backend/samples/test_pricing.py` | `474628CE033206E2A973F484E0DE6C83B3FCDA66ABEDE81E5F8DF0AE821890B7` |

Final validation for this refresh: backend `70 passed`, Ruff clean, frontend
`13 passed`, production build successful, and demo tests `4 passed`. The local
API `/health`, `/api/ollama/status`, and frontend root all returned HTTP 200.

