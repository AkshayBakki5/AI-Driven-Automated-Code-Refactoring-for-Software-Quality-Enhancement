from dataclasses import FrozenInstanceError

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.snapshots import snapshot_store

client = TestClient(app)


def test_sample_list_discovers_all_paired_modules() -> None:
    response = client.get("/api/samples")

    assert response.status_code == 200
    assert [
        (sample["sample_id"], sample["module_name"], sample["test_module_name"])
        for sample in response.json()
    ] == [
        ("cart", "cart.py", "test_cart.py"),
        ("checkout", "checkout.py", "test_checkout.py"),
        ("pricing", "pricing.py", "test_pricing.py"),
    ]


def test_three_sample_modules_cover_the_canonical_rule_catalog() -> None:
    rules_by_sample = {}
    for sample_id in ("checkout", "cart", "pricing"):
        response = client.post("/api/scan", json={"sample_id": sample_id})
        assert response.status_code == 200
        rules_by_sample[sample_id] = {
            finding["rule_id"] for finding in response.json()["findings"]
        }

    all_rules = set().union(*rules_by_sample.values())
    assert all_rules == {*(f"R{number}" for number in range(1, 9)), "A1", "A2"}
    assert {"R3", "R4", "R5", "R6"} <= rules_by_sample["cart"]
    assert {"R1", "R2", "R7", "R8", "A1", "A2"} <= rules_by_sample["pricing"]


def test_sample_scan_returns_baseline_metrics_and_findings() -> None:
    response = client.post("/api/scan", json={"sample_id": "checkout"})

    assert response.status_code == 200
    body = response.json()
    assert body["module_name"] == "checkout.py"
    assert body["test_module_name"] == "test_checkout.py"
    assert body["has_test_module"] is True
    assert body["metrics"]["max_cc"] == 16
    assert body["metrics"]["sloc"] == 46
    assert body["metrics"]["mi"] == pytest.approx(45.491977048151824)
    assert body["total_smells"] == len(body["findings"]) == 22
    assert len({finding["finding_id"] for finding in body["findings"]}) == 22
    assert {
        "A1",
        "R1",
        "R2",
        "R4",
        "R8",
    }.issubset({finding["rule_id"] for finding in body["findings"]})
    assert any(
        finding["rule_id"] == "R4"
        and finding["symbol"] == "promo_campaign_id"
        and finding["line"] == 8
        for finding in body["findings"]
    )
    assert any(
        finding["rule_id"] == "R1"
        and finding["line"] == 23
        and "literal 15 " in finding["reason"]
        for finding in body["findings"]
    )


def test_pasted_scan_stores_a_frozen_original_snapshot() -> None:
    original_source = "def total(value):\n    return value + 2\n"
    request = {
        "module_name": "checkout.py",
        "source_code": original_source,
        "test_module_name": "test_checkout.py",
        "test_source_code": "def test_placeholder():\n    assert True\n",
    }
    response = client.post("/api/scan", json=request)

    assert response.status_code == 200
    first_snapshot_id = response.json()["snapshot_id"]
    snapshot = snapshot_store.get(first_snapshot_id)
    assert snapshot is not None
    assert snapshot.source_code == original_source
    assert snapshot.test_source_code == request["test_source_code"]
    with pytest.raises(FrozenInstanceError):
        snapshot.source_code = "changed"

    changed_request = {**request, "source_code": "def total(value):\n    return value\n"}
    second_response = client.post("/api/scan", json=changed_request)

    assert second_response.status_code == 200
    assert second_response.json()["snapshot_id"] != first_snapshot_id
    assert snapshot_store.get(first_snapshot_id).source_code == original_source


def test_scan_without_a_test_module_is_allowed_but_marked_missing() -> None:
    response = client.post(
        "/api/scan",
        json={
            "module_name": "checkout.py",
            "source_code": "def total(value):\n    return value\n",
        },
    )

    assert response.status_code == 200
    assert response.json()["has_test_module"] is False
    assert response.json()["test_module_name"] is None


def test_scan_rejects_invalid_python_and_unknown_samples() -> None:
    invalid_source = client.post(
        "/api/scan",
        json={"module_name": "checkout.py", "source_code": "def broken(:\n"},
    )
    unknown_sample = client.post("/api/scan", json={"sample_id": "unknown"})

    assert invalid_source.status_code == 422
    assert "Invalid Python syntax at line 1" in invalid_source.json()["detail"]
    assert unknown_sample.status_code == 404

