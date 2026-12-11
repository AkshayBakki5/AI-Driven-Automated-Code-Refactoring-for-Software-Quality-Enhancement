from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
CHECKOUT = Path(__file__).parents[1] / "samples" / "checkout.py"
TEST_CHECKOUT = Path(__file__).parents[1] / "samples" / "test_checkout.py"
CART = Path(__file__).parents[1] / "samples" / "cart.py"


def scan_checkout() -> dict:
    response = client.post("/api/scan", json={"sample_id": "checkout"})
    assert response.status_code == 200
    return response.json()


def selected_rule(scan: dict, rule_id: str) -> str:
    return next(
        finding["finding_id"]
        for finding in scan["findings"]
        if finding["rule_id"] == rule_id
    )


def verify_request(
    scan: dict,
    selected_rules: list[str],
    run_mode: str = "stub_good",
    excluded_symbols: list[str] | None = None,
) -> dict:
    return {
        "snapshot_id": scan["snapshot_id"],
        "selected_smell_ids": [
            selected_rule(scan, rule_id) for rule_id in selected_rules
        ],
        "skipped_smell_ids": [],
        "excluded_symbols": excluded_symbols or [],
        "run_mode": run_mode,
    }


def test_stub_good_accepts_checkout_after_both_gates_pass() -> None:
    scan = scan_checkout()
    response = client.post(
        "/api/refactor/verify",
        json=verify_request(
            scan,
            ["R8"],
            excluded_symbols=["promo_campaign_id"],
        ),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "Accepted"
    assert result["candidate_source"] != CHECKOUT.read_text(encoding="utf-8")
    assert result["excluded_symbols_preserved"] is True
    assert result["pytest"]["test_pass_rate"] == 1.0
    assert result["pytest"]["passed"] == 3
    assert result["metrics_after"]["max_cc"] < result["metrics_before"]["max_cc"]
    assert result["metrics_after"]["mi"] >= result["metrics_before"]["mi"]
    assert result["audit_log"][0]["status"] == "committed"
    assert result["engine_attribution"] == "tier2_scoped_ai"


@pytest.mark.parametrize(
    ("run_mode", "excluded_symbols", "reason_fragment"),
    [
        ("stub_bad_regression", [], "Gate A failed: the complete Test Module"),
        (
            "stub_bad_excluded",
            ["promo_campaign_id"],
            "Gate A failed: one or more Excluded Symbols changed",
        ),
        (
            "stub_bad_metrics",
            [],
            "Gate B failed: the selected smell remains",
        ),
    ],
)
def test_each_bad_stub_mode_rolls_back_the_candidate(
    run_mode: str,
    excluded_symbols: list[str],
    reason_fragment: str,
) -> None:
    scan = scan_checkout()
    response = client.post(
        "/api/refactor/verify",
        json=verify_request(
            scan,
            ["R8"],
            run_mode=run_mode,
            excluded_symbols=excluded_symbols,
        ),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "Rolled Back"
    assert result["candidate_source"] == CHECKOUT.read_text(encoding="utf-8")
    assert result["rollback_reason"].startswith(reason_fragment)
    assert result["audit_log"][0]["status"] == "skipped_rolled_back"


def test_incremental_loop_keeps_verified_tier1_win_when_r8_fails() -> None:
    scan = scan_checkout()
    response = client.post(
        "/api/refactor/verify",
        json=verify_request(
            scan,
            ["R4", "R8"],
            run_mode="stub_bad_regression",
        ),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "Partial Accepted"
    assert "promo_campaign_id=None" not in result["candidate_source"]
    assert "total = taxable + tax + shipping" in result["candidate_source"]
    assert [entry["status"] for entry in result["audit_log"]] == [
        "committed",
        "skipped_rolled_back",
    ]
    assert result["audit_log"][0]["engine_attribution"] == "tier1_deterministic"
    assert result["audit_log"][1]["reason"].startswith("Gate A failed")


def test_missing_test_module_runs_static_gates_and_accepts_candidate() -> None:
    source = "def total(value):\n    return value + 42\n"
    scan_response = client.post(
        "/api/scan",
        json={"module_name": "sample.py", "source_code": source},
    )
    assert scan_response.status_code == 200
    scan = scan_response.json()
    response = client.post(
        "/api/refactor/verify",
        json=verify_request(scan, ["R1"], run_mode="tier1_only"),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "Accepted"
    assert result["candidate_source"] != source
    assert result["pytest"] is None
    assert result["rollback_reason"] is None
    assert result["audit_log"][0]["status"] == "committed"
    assert "Static safety checks passed" in result["audit_log"][0]["reason"]


def test_empty_test_source_is_treated_as_not_provided() -> None:
    source = "def total(value):\n    return value + 42\n"
    scan_response = client.post(
        "/api/scan",
        json={
            "module_name": "sample.py",
            "source_code": source,
            "test_module_name": "test_sample.py",
            "test_source_code": "",
        },
    )
    assert scan_response.status_code == 200
    scan = scan_response.json()
    assert scan["has_test_module"] is False
    response = client.post(
        "/api/refactor/verify",
        json=verify_request(scan, ["R1"], run_mode="tier1_only"),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "Accepted"
    assert result["candidate_source"] != source
    assert result["pytest"] is None


@pytest.mark.parametrize(
    ("rule_id", "source", "test_source"),
    [
        (
            "R1",
            "def total():\n    return 42\n",
            "from snippet import total\n\ndef test_total():\n    assert total() == 42\n",
        ),
        (
            "R2",
            "def parse(value):\n    try:\n        return int(value)\n    except Exception:\n        pass\n    return None\n",
            "from snippet import parse\n\ndef test_parse_fallback():\n    assert parse('bad') is None\n",
        ),
    ],
)
def test_defensive_tier1_refactors_commit_despite_small_mi_dips(
    rule_id: str,
    source: str,
    test_source: str,
) -> None:
    scan_response = client.post(
        "/api/scan",
        json={
            "module_name": "snippet.py",
            "source_code": source,
            "test_module_name": "test_snippet.py",
            "test_source_code": test_source,
        },
    )
    assert scan_response.status_code == 200
    scan = scan_response.json()
    response = client.post(
        "/api/refactor/verify",
        json=verify_request(scan, [rule_id], run_mode="tier1_only"),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "Accepted"
    assert result["candidate_source"] != source
    assert result["selected_smells_fixed"] == [rule_id]
    assert result["pytest"]["test_pass_rate"] == 1.0
    assert result["metrics_after"]["sqale_debt_minutes"] < result["metrics_before"]["sqale_debt_minutes"]
    assert result["metrics_after"]["mi"] >= result["metrics_before"]["mi"] - 5.0


def test_r5_commits_with_single_point_complexity_exception() -> None:
    scan = client.post("/api/scan", json={"sample_id": "cart"}).json()
    r5_id = selected_rule(scan, "R5")
    response = client.post(
        "/api/refactor/verify",
        json=verify_request(
            scan,
            ["R5"],
            run_mode="tier1_only",
            excluded_symbols=["abandoned_cart_token"],
        ),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "Accepted"
    assert result["selected_smells_fixed"] == ["R5"]
    assert result["audit_log"][0]["finding_id"] == r5_id
    assert result["metrics_after"]["max_cc"] <= result["metrics_before"]["max_cc"] + 1
    assert result["metrics_after"]["mi"] >= result["metrics_before"]["mi"] - 5.0
    assert result["metrics_after"]["sqale_debt_minutes"] < result["metrics_before"]["sqale_debt_minutes"]
    assert result["pytest"]["test_pass_rate"] == 1.0


def test_pytest_runner_enforces_timeout_in_temporary_directory() -> None:
    from app.test_runner import run_pytest

    result = run_pytest(
        "snippet.py",
        "def loop_forever():\n    while True:\n        pass\n",
        "test_snippet.py",
        "from snippet import loop_forever\n\ndef test_timeout():\n    loop_forever()\n",
        timeout_seconds=1,
    )

    assert result.timed_out is True
    assert result.test_pass_rate == 0.0
    assert result.exit_code is None

