import csv
import io
import json

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_reverify_checks_the_accepted_hunks_and_exports_verified_data() -> None:
    scan = client.post("/api/scan", json={"sample_id": "checkout"}).json()
    r4_id = next(
        finding["finding_id"]
        for finding in scan["findings"]
        if finding["rule_id"] == "R4"
    )
    verified = client.post(
        "/api/refactor/verify",
        json={
            "snapshot_id": scan["snapshot_id"],
            "selected_smell_ids": [r4_id],
            "skipped_smell_ids": [],
            "excluded_symbols": [],
            "run_mode": "tier1_only",
        },
    )
    assert verified.status_code == 200
    first_result = verified.json()
    assert first_result["verdict"] == "Accepted"
    assert first_result["diff_hunks"]

    reverified = client.post(
        "/api/refactor/reverify",
        json={
            "snapshot_id": scan["snapshot_id"],
            "accepted_hunk_ids": [
                hunk["hunk_id"] for hunk in first_result["diff_hunks"]
            ],
            "excluded_symbols": [],
            "candidate_source": first_result["candidate_source"],
            "selected_smell_ids": [r4_id],
            "run_mode": "tier1_only",
        },
    )

    assert reverified.status_code == 200
    result = reverified.json()
    assert result["verdict"] == "Accepted"
    assert result["candidate_source"] == first_result["candidate_source"]
    assert result["pytest"]["test_pass_rate"] == 1.0
    assert result["selected_smells_fixed"] == ["R4"]

    exported = client.post(
        "/api/export",
        json={"verification_id": result["verification_id"]},
    )
    assert exported.status_code == 200
    export_body = exported.json()
    assert export_body["source_exportable"] is True
    assert export_body["source_filename"] == "checkout.py"
    assert export_body["source_code"] == result["candidate_source"]
    evidence = json.loads(export_body["evidence_json"])
    assert evidence["run_mode"] == "tier1_only"
    assert evidence["selected_smells_fixed"] == ["R4"]
    assert evidence["sqale_debt_before"] >= evidence["sqale_debt_after"]
    csv_row = next(csv.DictReader(io.StringIO(export_body["evidence_csv"])))
    assert csv_row["module_name"] == "checkout.py"
    assert csv_row["model_used"] == ""


def test_reverify_rolls_back_when_no_hunks_are_kept() -> None:
    source = "def total():\n    return 40 + 2\n"
    tests = "from sample import total\n\ndef test_total():\n    assert total() == 42\n"
    scan = client.post(
        "/api/scan",
        json={
            "module_name": "sample.py",
            "source_code": source,
            "test_module_name": "test_sample.py",
            "test_source_code": tests,
        },
    ).json()
    r1_id = next(
        finding["finding_id"]
        for finding in scan["findings"]
        if finding["rule_id"] == "R1"
    )
    verified = client.post(
        "/api/refactor/verify",
        json={
            "snapshot_id": scan["snapshot_id"],
            "selected_smell_ids": [r1_id],
            "skipped_smell_ids": [],
            "excluded_symbols": [],
            "run_mode": "tier1_only",
        },
    ).json()
    result = client.post(
        "/api/refactor/reverify",
        json={
            "snapshot_id": scan["snapshot_id"],
            "accepted_hunk_ids": [],
            "excluded_symbols": [],
            "candidate_source": verified["candidate_source"],
            "selected_smell_ids": [r1_id],
            "run_mode": "tier1_only",
        },
    )

    assert result.status_code == 200
    assert result.json()["verdict"] == "Rolled Back"
    assert result.json()["candidate_source"] == source


def test_export_reports_only_findings_actually_eliminated() -> None:
    scan = client.post("/api/scan", json={"sample_id": "checkout"}).json()
    r8_id = next(
        finding["finding_id"]
        for finding in scan["findings"]
        if finding["rule_id"] == "R8"
    )
    verified = client.post(
        "/api/refactor/verify",
        json={
            "snapshot_id": scan["snapshot_id"],
            "selected_smell_ids": [r8_id],
            "skipped_smell_ids": [],
            "excluded_symbols": ["promo_campaign_id"],
            "run_mode": "stub_good",
        },
    )

    assert verified.status_code == 200
    result = verified.json()
    assert any(entry["status"] == "committed" for entry in result["audit_log"])

    exported = client.post(
        "/api/export",
        json={"verification_id": result["verification_id"]},
    )

    assert exported.status_code == 200
    assert (
        exported.json()["evidence"]["selected_smells_fixed"]
        == result["selected_smells_fixed"]
    )


def test_reverify_rejects_unknown_hunks() -> None:
    source = "def total():\n    return 42\n"
    scan = client.post(
        "/api/scan",
        json={"module_name": "sample.py", "source_code": source},
    ).json()
    result = client.post(
        "/api/refactor/reverify",
        json={
            "snapshot_id": scan["snapshot_id"],
            "accepted_hunk_ids": ["unknown"],
            "excluded_symbols": [],
            "candidate_source": "def total():\n    return 43\n",
        },
    )

    assert result.status_code == 422
    assert "Unknown diff hunk ID" in result.json()["detail"]


def test_export_requires_a_known_verification_id() -> None:
    response = client.post(
        "/api/export",
        json={"verification_id": "unknown"},
    )

    assert response.status_code == 404
    assert "Unknown verification_id" in response.json()["detail"]
