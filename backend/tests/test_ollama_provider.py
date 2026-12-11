import json
from typing import Self
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ollama_provider import (
    OllamaRefactorProvider,
    check_ollama_status,
)
from app.schemas import OllamaStatusResponse, SmellFinding

client = TestClient(app)


class FakeResponse:
    def __init__(self, payload: object) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.payload


def test_status_lists_models_and_prefers_installed_coding_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.ollama_provider.urlopen",
        lambda request, timeout: FakeResponse(
            {
                "models": [
                    {"name": "llama3.2:latest"},
                    {"name": "qwen2.5-coder:3b"},
                    {"name": "qwen2.5-coder:7b"},
                ]
            }
        ),
    )

    status = check_ollama_status("http://127.0.0.1:11434/")

    assert status.running is True
    assert status.base_url == "http://127.0.0.1:11434"
    assert status.models == [
        "llama3.2:latest",
        "qwen2.5-coder:3b",
        "qwen2.5-coder:7b",
    ]
    assert status.recommended_model == "qwen2.5-coder:7b"
    assert status.error is None


def test_status_returns_a_plain_language_offline_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_request(request: object, timeout: int) -> None:
        raise URLError("connection refused")

    monkeypatch.setattr("app.ollama_provider.urlopen", fail_request)

    status = check_ollama_status()

    assert status.running is False
    assert status.models == []
    assert "Start Ollama" in status.error


def test_generate_sends_json_schema_and_excluded_symbols(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status = OllamaStatusResponse(
        running=True,
        base_url="http://127.0.0.1:11434",
        models=["qwen2.5-coder:7b"],
        recommended_model="qwen2.5-coder:7b",
        error=None,
    )
    monkeypatch.setattr("app.ollama_provider.check_ollama_status", lambda _: status)
    captured: dict[str, object] = {}

    def respond(request: object, timeout: int) -> FakeResponse:
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "refactored_code": "def total():\n    return 2\n",
                            "summary": "Extracted a named constant.",
                        }
                    )
                }
            }
        )

    monkeypatch.setattr("app.ollama_provider.urlopen", respond)
    finding = SmellFinding(
        rule_id="R1",
        line=2,
        column=18,
        symbol="total",
        severity="medium",
        reason="Numeric literal 2 is embedded in logic; extract a named constant.",
        source="ast",
    )

    result = OllamaRefactorProvider().generate(
        "def total():\n    return 2\n",
        [finding],
        [],
        ["promo_campaign_id"],
        "ollama_verified",
        model="qwen2.5-coder:7b",
        failure_feedback="Gate A failed: a test assertion did not pass.",
    )

    request = captured["request"]
    body = json.loads(request.data.decode("utf-8"))
    assert captured["timeout"] == 120
    assert body["stream"] is False
    assert body["options"] == {"temperature": 0}
    assert body["format"]["required"] == ["refactored_code", "summary"]
    assert body["model"] == "qwen2.5-coder:7b"
    assert "promo_campaign_id" in body["messages"][1]["content"]
    assert "Gate A failed" in body["messages"][1]["content"]
    assert result == "def total():\n    return 2\n"


def test_missing_local_model_is_a_service_unavailable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status = OllamaStatusResponse(
        running=True,
        base_url="http://127.0.0.1:11434",
        models=["qwen2.5-coder:3b"],
        recommended_model="qwen2.5-coder:3b",
        error=None,
    )
    monkeypatch.setattr("app.ollama_provider.check_ollama_status", lambda _: status)
    scan = client.post("/api/scan", json={"sample_id": "checkout"}).json()
    r8_id = next(
        finding["finding_id"]
        for finding in scan["findings"]
        if finding["rule_id"] == "R8"
    )
    response = client.post(
        "/api/refactor/verify",
        json={
            "snapshot_id": scan["snapshot_id"],
            "selected_smell_ids": [r8_id],
            "skipped_smell_ids": [],
            "excluded_symbols": [],
            "run_mode": "ollama_verified",
            "ollama_model": "not-installed:latest",
        },
    )

    assert response.status_code == 503
    assert "not installed" in response.json()["detail"]


def test_ollama_status_endpoint_returns_structured_local_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status = OllamaStatusResponse(
        running=True,
        base_url="http://127.0.0.1:11434",
        models=["qwen2.5-coder:3b"],
        recommended_model="qwen2.5-coder:3b",
        error=None,
    )
    monkeypatch.setattr("app.api.check_ollama_status", lambda: status)

    response = client.get("/api/ollama/status")

    assert response.status_code == 200
    assert response.json()["recommended_model"] == "qwen2.5-coder:3b"
