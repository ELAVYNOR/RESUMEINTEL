# ======================================================================
# from test_openrouter_client.py
# ======================================================================
import httpx
import pytest
from backend.ai import analyzer, openrouter_client as client

@pytest.fixture()
def settings(monkeypatch):
    monkeypatch.setattr(client, 'is_production', lambda: False)
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-key')
    monkeypatch.setenv('OPENROUTER_MODEL', 'vendor/model')


@pytest.mark.usefixtures("settings")
def test_request(monkeypatch):
    def handler(request):
        import json
        body = json.loads(request.content)
        assert body['model'] == 'vendor/model'
        assert body['provider'] == {'allow_fallbacks': False}
        assert request.url.host == 'openrouter.ai'
        assert request.headers['Authorization'] == 'Bearer test-key'
        return httpx.Response(200, json={'choices':[{'message':{'content':'{"ok":true}'},'finish_reason':'stop'}]})
    monkeypatch.setattr(client, '_transport', httpx.MockTransport(handler))
    assert client.openrouter_generate('JSON') == '{"ok":true}'


@pytest.mark.usefixtures("settings")
def test_response_usage_metadata_is_forwarded(monkeypatch):
    reports = []

    def handler(request):
        return httpx.Response(
            200,
            json={
                "model": "resolved/model",
                "choices": [{"message": {"content": "answer"}, "finish_reason": "stop"}],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 8,
                    "total_tokens": 20,
                    "completion_tokens_details": {"reasoning_tokens": 3},
                },
            },
        )

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(
        client.diagnostics,
        "usage",
        lambda *args, **kwargs: reports.append((args, kwargs)),
    )
    assert client.openrouter_generate("prompt") == "answer"
    assert reports == [
        (
            ("openrouter", 12, 8),
            {"total": 20, "reasoning": 3, "model": "resolved/model"},
        )
    ]


@pytest.mark.usefixtures("settings")
def test_reasoning_effort_defaults_to_low(monkeypatch):
    monkeypatch.delenv("OPENROUTER_REASONING_EFFORT", raising=False)
    assert client.openrouter_settings()["reasoning"] == "low"


@pytest.mark.usefixtures("settings")
def test_token_growth_retries_five_times(monkeypatch):
    import json

    token_limits = []

    def handler(request):
        body = json.loads(request.content)
        token_limits.append(body["max_tokens"])
        finish = "length" if len(token_limits) <= 5 else "stop"
        content = "partial" if finish == "length" else "complete"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}, "finish_reason": finish}],
                "usage": {},
            },
        )

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(handler))
    assert client.openrouter_generate("JSON", max_output_tokens=1) == "complete"
    assert token_limits == [1, 3, 9, 27, 81, 243]


@pytest.mark.usefixtures("settings")
def test_token_growth_has_no_assumed_provider_cap(monkeypatch):
    import json

    token_limits = []

    def handler(request):
        body = json.loads(request.content)
        token_limits.append(body["max_tokens"])
        finish = "length" if len(token_limits) == 1 else "stop"
        content = "partial" if finish == "length" else "complete"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}, "finish_reason": finish}],
                "usage": {},
            },
        )

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(handler))
    assert client.openrouter_generate("JSON", max_output_tokens=50_000) == "complete"
    assert token_limits == [50_000, 150_000]


@pytest.mark.usefixtures("settings")
def test_quota_no_retry(monkeypatch):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, json={'error':'insufficient_quota'})
    monkeypatch.setattr(client, '_transport', httpx.MockTransport(handler))
    with pytest.raises(RuntimeError, match='429'):
        client.openrouter_generate('JSON')
    assert len(calls) == 1


@pytest.mark.usefixtures("settings")
def test_auto_provider_routes_requests_to_openrouter(monkeypatch):
    monkeypatch.setattr(analyzer, "is_production", lambda: False)
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("LLM_FALLBACK", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "vendor/model")
    for prefix in ("GOOGLE", "META"):
        monkeypatch.setenv(f"{prefix}_API_KEY", "")
        monkeypatch.setenv(f"{prefix}_MODEL", "")
    calls = []
    monkeypatch.setattr(analyzer, "openrouter_generate",
                        lambda prompt, **kwargs: calls.append(prompt) or "answer")

    assert analyzer.default_provider() == "openrouter"
    with analyzer.use_provider("openrouter"):
        assert analyzer.analyze("prompt") == "answer"
    assert calls == ["prompt"]


# ======================================================================
# from test_provider.py
# ======================================================================
"""Check that analyze() uses the provider chosen in .env.

Run from the project root:

    python -m tests.test_provider
"""

import logging
import time


from backend.ai.analyzer import active_provider, analyze, provider_status


def main():
    print("status  :", provider_status())
    print("using   :", active_provider())

    started = time.perf_counter()
    answer = analyze(
        'Reply with only this JSON: {"ok": true}',
        max_output_tokens=200,
    )
    print("answer  :", answer)
    print(f"time    : {time.perf_counter() - started:.1f}s")




# ======================================================================
# from test_meta.py
# ======================================================================
"""Live check for the Meta API. Run from the project root:

    python -m tests.test_meta

It prints which settings it found, sends one tiny request and shows the answer.
"""
import json
import logging
import time


from backend.ai.meta_client import meta_generate, meta_settings


def main_meta():
    s = meta_settings()
    print("model   :", s["model"] or "(missing META_MODEL)")
    print("base    :", s["base"])
    print("api key :", "found" if s["api_key"] else "(missing META_API_KEY)")
    print("reason  :", s["reasoning"] or "(not set)")
    print("json    :", "on" if s["json_mode"] else "off")

    started = time.perf_counter()
    answer = meta_generate(
        'Reply with only this JSON and nothing else: {"ok": true, "word": "ready"}',
        max_output_tokens=200,
        json_mode=True,
    )
    seconds = time.perf_counter() - started

    print("\nanswer  :", answer)
    print(f"time    : {seconds:.1f}s")

    text = answer.replace("```json", "").replace("```", "").strip()
    start, end = text.find("{"), text.rfind("}")
    try:
        parsed = json.loads(text[start:end + 1])
        print("JSON    : OK", parsed)
    except Exception:
        print("JSON    : answer is not valid JSON (the app can still read most answers, tell me this line)")


if __name__ == "__main__":
    # python -m tests.test_providers        -> provider from .env
    # python -m tests.test_providers meta   -> Meta live check
    import sys
    logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    main_meta() if "meta" in sys.argv[1:] else main()
