"""Provider failure handling and token accounting (offline, no key or network)."""
import json

import pytest
from fastapi.testclient import TestClient

from backend.ai import analyzer, diagnostics
from backend.ai.budget import BudgetExhausted
from backend.qito.errors import ProviderError, classify


@pytest.mark.parametrize("status", [520, 521, 522, 523, 524, 529])
def test_gateway_and_overloaded_answers_are_retried(status):
    body = json.dumps({"error": {"message": "Provider returned error", "code": status}})
    failure = classify(status, body)
    assert failure.kind == "transient" and failure.retryable


def test_long_prompt_refusal_is_named():
    assert classify(400, "prompt is too long: 9 tokens > 8 maximum").kind == "payload_too_large"


def test_token_limit_counts_thinking_tokens_reported_only_in_total():
    with diagnostics.run():
        diagnostics.usage("gemini", 1000, 200, total=9200, reasoning=8000)
        diagnostics.usage("meta", 100, 50)
        diagnostics.usage("openrouter", 10, None)
        assert diagnostics.tokens_used() == 9200 + 150 + 10


@pytest.mark.parametrize("error, status, text", [
    (ProviderError("private detail", "rate_limit", 429), 429, "limit reached"),
    (ProviderError("private detail", "authentication", 401), 400, "API key"),
    (ProviderError("private detail", "transient", 503), 504, "did not respond"),
    (BudgetExhausted("call_budget_exhausted"), 400, "Generation stopped"),
])
def test_unhandled_routes_report_provider_failures(monkeypatch, error, status, text):
    from backend.main import app

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setenv("GOOGLE_API_KEY", "offline")
    monkeypatch.setenv("GOOGLE_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr(analyzer, "analyze", fail)
    response = TestClient(app, raise_server_exceptions=False).post(
        "/ai/job-description/analyze",
        json={"job_description": "Backend developer. Required: Python and SQL. " * 4})
    assert response.status_code == status
    assert text in response.json()["detail"] and "private" not in response.text


@pytest.mark.parametrize("name", ["openrouter", "meta"])
def test_client_recovers_from_one_overloaded_answer(monkeypatch, name):
    import httpx

    from backend.ai import budget, meta_client, openrouter_client

    client = openrouter_client if name == "openrouter" else meta_client
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            return httpx.Response(529, json={"error": {"message": "Overloaded"}})
        return httpx.Response(200, json={"choices": [
            {"message": {"content": "ok"}, "finish_reason": "stop"}]})

    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.setenv(f"{name.upper()}_API_KEY", "offline")
    monkeypatch.setenv(f"{name.upper()}_MODEL", "test/model")
    monkeypatch.setattr(client, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(budget, "retry_sleep", lambda seconds: None)
    generate = client.openrouter_generate if name == "openrouter" else client.meta_generate
    assert generate("hello") == "ok"
    assert len(sent) == 2 and sent[0] == sent[1]
