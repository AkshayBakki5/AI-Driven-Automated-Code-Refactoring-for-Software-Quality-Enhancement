from collections import Counter

from fastapi.testclient import TestClient

from app.analysis import analyze_source
from app.main import app
from app.refactoring import generate_refactor_candidate
from app.schemas import (
    RefactorCandidateRequest,
    SmellFinding,
    StubRunMode,
)
from app.snapshots import snapshot_store

client = TestClient(app)


def scan_checkout() -> dict:
    response = client.post("/api/scan", json={"sample_id": "checkout"})

    assert response.status_code == 200
    return response.json()


def candidate_request(
    scan: dict,
    run_mode: StubRunMode,
    selected_rule: str = "R8",
    skipped_rule: str = "R2",
) -> dict:
    by_rule = {
        finding["rule_id"]: finding["finding_id"]
        for finding in scan["findings"]
        if finding["rule_id"] in {selected_rule, skipped_rule}
    }
    return {
        "snapshot_id": scan["snapshot_id"],
        "selected_smell_ids": [by_rule[selected_rule]],
        "skipped_smell_ids": [by_rule[skipped_rule]],
        "excluded_symbols": ["promo_campaign_id"],
        "run_mode": run_mode,
    }


class RecordingProvider:
    def __init__(self) -> None:
        self.received: tuple[
            str,
            list[SmellFinding],
            list[SmellFinding],
            list[str],
            StubRunMode,
        ] | None = None

    def generate(
        self,
        baseline_source: str,
        selected_smells: list[SmellFinding],
        skipped_smells: list[SmellFinding],
        excluded_symbols: list[str],
        run_mode: StubRunMode,
    ) -> str:
        self.received = (
            baseline_source,
            selected_smells,
            skipped_smells,
            excluded_symbols,
            run_mode,
        )
        return baseline_source


def test_refactor_scope_sends_only_selected_and_separates_skips_and_exclusions() -> None:
    scan = scan_checkout()
    request = candidate_request(scan, "stub_bad_metrics")
    provider = RecordingProvider()

    candidate = generate_refactor_candidate(
        RefactorCandidateRequest.model_validate(request),
        provider=provider,
    )
    assert provider.received is not None
    baseline_source, selected, skipped, excluded, run_mode = provider.received
    assert baseline_source == snapshot_store.get(scan["snapshot_id"]).source_code
    assert [finding.rule_id for finding in selected] == ["R8"]
    assert [finding.rule_id for finding in skipped] == ["R2"]
    assert excluded == ["promo_campaign_id"]
    assert run_mode == "stub_bad_metrics"
    assert candidate.scope_payload.selected_smells == selected
    assert candidate.scope_payload.skipped_smells == skipped
    assert candidate.scope_payload.excluded_symbols == excluded
    assert candidate.status == "unverified"


def test_candidate_rejects_finding_ids_from_another_scan() -> None:
    scan = scan_checkout()
    response = client.post(
        "/api/refactor/candidate",
        json={
            "snapshot_id": scan["snapshot_id"],
            "selected_smell_ids": ["not-in-this-snapshot"],
            "skipped_smell_ids": [],
            "excluded_symbols": [],
            "run_mode": "stub_good",
        },
    )

    assert response.status_code == 422
    assert "do not belong to snapshot" in response.json()["detail"]


def test_stub_good_is_deterministic_scoped_and_improves_radon_metrics() -> None:
    scan = scan_checkout()
    request = candidate_request(scan, "stub_good")
    first = client.post("/api/refactor/candidate", json=request)
    second = client.post("/api/refactor/candidate", json=request)

    assert first.status_code == second.status_code == 200
    first_body = first.json()
    second_body = second.json()
    candidate_source = first_body["candidate_source"]
    assert candidate_source == second_body["candidate_source"]
    assert candidate_source != snapshot_store.get(scan["snapshot_id"]).source_code
    assert "promo_campaign_id=None" in candidate_source
    assert "except Exception:\n        pass" in candidate_source
    assert "def _calculate_discount(" in candidate_source
    assert first_body["status"] == "unverified"

    baseline = analyze_source(
        snapshot_store.get(scan["snapshot_id"]).source_code,
        "checkout.py",
    )
    candidate = analyze_source(candidate_source, "checkout.py")
    baseline_rule_counts = Counter(finding.rule_id for finding in baseline.findings)
    candidate_rule_counts = Counter(finding.rule_id for finding in candidate.findings)
    assert candidate_rule_counts["R8"] <= baseline_rule_counts["R8"]
    for rule_id, count in baseline_rule_counts.items():
        assert candidate_rule_counts[rule_id] <= count
    assert (
        candidate.metrics.max_cc < baseline.metrics.max_cc
        or candidate.metrics.mi > baseline.metrics.mi
    )
    assert "R8" in {
        finding["rule_id"]
        for finding in first_body["scope_payload"]["selected_smells"]
    }
    assert "R2" in {
        finding["rule_id"]
        for finding in first_body["scope_payload"]["skipped_smells"]
    }


def test_stub_good_changes_only_the_selected_magic_number() -> None:
    scan = scan_checkout()
    magic_findings = [
        finding
        for finding in scan["findings"]
        if finding["rule_id"] == "R1"
    ]
    selected = next(finding for finding in magic_findings if "literal 50 " in finding["reason"])
    skipped = next(finding for finding in magic_findings if "literal 75 " in finding["reason"])
    response = client.post(
        "/api/refactor/candidate",
        json={
            "snapshot_id": scan["snapshot_id"],
            "selected_smell_ids": [selected["finding_id"]],
            "skipped_smell_ids": [skipped["finding_id"]],
            "excluded_symbols": [],
            "run_mode": "stub_good",
        },
    )

    assert response.status_code == 200
    source = response.json()["candidate_source"]
    assert "CHECKOUT_50 = 50" in source
    assert "subtotal >= CHECKOUT_50" in source
    assert "subtotal < 75" in source
    assert "CHECKOUT_75" not in source


def test_stub_good_combines_selected_magic_and_nesting_findings() -> None:
    scan = scan_checkout()
    deep = next(
        finding
        for finding in scan["findings"]
        if finding["rule_id"] == "R8"
    )
    selected_magic = next(
        finding
        for finding in scan["findings"]
        if finding["rule_id"] == "R1"
        and "literal 50 " in finding["reason"]
    )
    response = client.post(
        "/api/refactor/candidate",
        json={
            "snapshot_id": scan["snapshot_id"],
            "selected_smell_ids": [
                deep["finding_id"],
                selected_magic["finding_id"],
            ],
            "skipped_smell_ids": [],
            "excluded_symbols": [],
            "run_mode": "stub_good",
        },
    )

    assert response.status_code == 200
    source = response.json()["candidate_source"]
    assert "def _calculate_discount(" in source
    assert "subtotal >= CHECKOUT_50" in source
    assert "CHECKOUT_50 = 50" in source


def test_stub_good_does_not_change_an_excluded_function_scope() -> None:
    scan = scan_checkout()
    request = candidate_request(scan, "stub_good")
    request["excluded_symbols"] = ["calculate_checkout"]
    response = client.post("/api/refactor/candidate", json=request)

    assert response.status_code == 200
    assert response.json()["candidate_source"] == snapshot_store.get(
        scan["snapshot_id"]
    ).source_code


def test_all_bad_stub_modes_produce_their_intended_stage_four_inputs() -> None:
    scan = scan_checkout()
    baseline_source = snapshot_store.get(scan["snapshot_id"]).source_code
    expected_modes = (
        "stub_bad_regression",
        "stub_bad_excluded",
        "stub_bad_metrics",
    )

    for run_mode in expected_modes:
        response = client.post(
            "/api/refactor/candidate",
            json=candidate_request(scan, run_mode),
        )
        assert response.status_code == 200
        candidate_source = response.json()["candidate_source"]
        if run_mode == "stub_bad_regression":
            assert "total = taxable + tax + shipping" not in candidate_source
            assert "total = taxable" in candidate_source
        elif run_mode == "stub_bad_excluded":
            assert "promo_campaign_id=None" not in candidate_source
            assert "promo_campaign_id_renamed" in candidate_source
        else:
            assert candidate_source == baseline_source
