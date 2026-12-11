from fastapi.testclient import TestClient

from app.ai_stub import StubRefactorProvider
from app.main import app
from app.schemas import RefactorVerificationRequest, SmellFinding
from app.verification import verify_refactor

client = TestClient(app)


def _checkout_request(run_mode: str, selected_rules: list[str]):
    scan = client.post("/api/scan", json={"sample_id": "checkout"}).json()
    ids = {
        finding["rule_id"]: finding["finding_id"]
        for finding in scan["findings"]
    }
    return RefactorVerificationRequest(
        snapshot_id=scan["snapshot_id"],
        selected_smell_ids=[ids[rule] for rule in selected_rules],
        skipped_smell_ids=[],
        excluded_symbols=[],
        run_mode=run_mode,
    )


def test_tier1_only_does_not_call_a_provider_for_r8() -> None:
    class UnexpectedProvider:
        def generate(self, *args: object, **kwargs: object) -> str:
            raise AssertionError("Tier 1-only mode must not call an AI provider.")

    result = verify_refactor(
        _checkout_request("tier1_only", ["R8"]),
        provider=UnexpectedProvider(),
    )

    assert result.verdict == "Rolled Back"
    assert "Tier 1-only mode" in result.audit_log[0].reason
    assert result.model_used is None


def test_ollama_verified_passes_gate_failure_to_one_repair_retry() -> None:
    class RepairProvider:
        def __init__(self) -> None:
            self.feedback: list[str | None] = []

        def generate(
            self,
            baseline_source: str,
            selected_smells: list[SmellFinding],
            skipped_smells: list[SmellFinding],
            excluded_symbols: list[str],
            run_mode: str,
            *,
            model: str | None = None,
            failure_feedback: str | None = None,
        ) -> str:
            self.feedback.append(failure_feedback)
            if len(self.feedback) == 1:
                return "def invalid(:\n"
            return StubRefactorProvider().generate(
                baseline_source,
                selected_smells,
                skipped_smells,
                excluded_symbols,
                run_mode,
            )

    provider = RepairProvider()
    result = verify_refactor(
        _checkout_request("ollama_verified", ["R8"]),
        provider=provider,
    )

    assert len(provider.feedback) == 2
    assert provider.feedback[0] is None
    assert provider.feedback[1] is not None
    assert "Gate A failed: invalid Python syntax" in provider.feedback[1]
    assert result.verdict == "Accepted"
    assert result.pytest is not None and result.pytest.test_pass_rate == 1.0


def test_raw_ollama_sends_all_selected_findings_in_one_call() -> None:
    class CaptureProvider:
        def __init__(self) -> None:
            self.calls: list[tuple[list[SmellFinding], str]] = []

        def generate(
            self,
            baseline_source: str,
            selected_smells: list[SmellFinding],
            skipped_smells: list[SmellFinding],
            excluded_symbols: list[str],
            run_mode: str,
            *,
            model: str | None = None,
            failure_feedback: str | None = None,
        ) -> str:
            self.calls.append((selected_smells, run_mode))
            return baseline_source

    provider = CaptureProvider()
    result = verify_refactor(
        _checkout_request("raw_ollama", ["R4", "R8"]),
        provider=provider,
    )

    assert len(provider.calls) == 1
    assert {finding.rule_id for finding in provider.calls[0][0]} == {"R4", "R8"}
    assert provider.calls[0][1] == "raw_ollama"
    assert result.verdict == "Rolled Back"
    assert result.engine_attribution == "raw_ollama"
