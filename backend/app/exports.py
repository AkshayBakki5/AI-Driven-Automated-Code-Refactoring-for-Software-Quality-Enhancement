import csv
import io
import json

from app.schemas import RefactorExportResponse
from app.verification_store import verification_store

EVIDENCE_FIELDS = (
    "module_name",
    "run_mode",
    "smells_before",
    "smells_after",
    "selected_smells_fixed",
    "excluded_symbols_preserved",
    "max_cc_before",
    "max_cc_after",
    "mi_before",
    "mi_after",
    "sloc_before",
    "sloc_after",
    "test_pass_rate",
    "verdict",
    "rollback_reason",
    "duration_ms",
    "sqale_debt_before",
    "sqale_debt_after",
    "engine_attribution",
    "model_used",
)


def _csv_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def export_verification(verification_id: str) -> RefactorExportResponse:
    result = verification_store.get(verification_id)
    evidence: dict[str, object] = {
        "module_name": result.module_name,
        "run_mode": result.run_mode,
        "smells_before": result.metrics_before.smell_count,
        "smells_after": result.metrics_after.smell_count,
        "selected_smells_fixed": list(
            dict.fromkeys(result.selected_smells_fixed)
        ),
        "excluded_symbols_preserved": result.excluded_symbols_preserved,
        "max_cc_before": result.metrics_before.max_cc,
        "max_cc_after": result.metrics_after.max_cc,
        "mi_before": result.metrics_before.mi,
        "mi_after": result.metrics_after.mi,
        "sloc_before": result.metrics_before.sloc,
        "sloc_after": result.metrics_after.sloc,
        "test_pass_rate": (
            result.pytest.test_pass_rate if result.pytest is not None else None
        ),
        "verdict": result.verdict,
        "rollback_reason": result.rollback_reason,
        "duration_ms": result.duration_ms,
        "sqale_debt_before": result.metrics_before.sqale_debt_minutes,
        "sqale_debt_after": result.metrics_after.sqale_debt_minutes,
        "engine_attribution": result.engine_attribution,
        "model_used": result.model_used,
    }
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=EVIDENCE_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerow({key: _csv_value(evidence[key]) for key in EVIDENCE_FIELDS})
    return RefactorExportResponse(
        verification_id=verification_id,
        module_name=result.module_name,
        source_filename=result.module_name,
        source_exportable=result.verdict != "Rolled Back",
        source_code=result.candidate_source,
        evidence=evidence,
        evidence_json=json.dumps(evidence, ensure_ascii=False, indent=2),
        evidence_csv=buffer.getvalue(),
    )
