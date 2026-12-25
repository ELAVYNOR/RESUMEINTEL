import json
from types import SimpleNamespace

import httpx

from backend.ai import analyzer, meta_client
from backend.ai import diagnostics
from backend.qito import capabilities


def setup_function():
    capabilities.reset()


def teardown_function():
    capabilities.reset()


def test_meta_retries_rate_limit_using_retry_after(monkeypatch):
    monkeypatch.setattr(meta_client, "is_production", lambda: False)
    monkeypatch.setenv("META_API_KEY", "test-key")
    monkeypatch.setenv("META_MODEL", "test-model")
    responses = iter([
        httpx.Response(429, headers={"Retry-After": "0"}),
        httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "done"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5},
            },
        ),
    ])
    calls = []

    def handler(request):
        calls.append(request)
        return next(responses)

    monkeypatch.setattr(meta_client, "_transport", httpx.MockTransport(handler))
    assert meta_client.meta_generate("prompt") == "done"
    assert len(calls) == 2


def test_meta_output_growth_has_no_assumed_provider_cap(monkeypatch):
    monkeypatch.setattr(meta_client, "is_production", lambda: False)
    monkeypatch.setenv("META_API_KEY", "test-key")
    monkeypatch.setenv("META_MODEL", "test-model")
    limits = []

    def handler(request):
        limits.append(json.loads(request.content)["max_tokens"])
        if len(limits) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "partial"}, "finish_reason": "length"}],
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "complete"}, "finish_reason": "stop"}],
            },
        )

    monkeypatch.setattr(meta_client, "_transport", httpx.MockTransport(handler))
    assert meta_client.meta_generate("prompt", max_output_tokens=50_000) == "complete"
    assert limits == [50_000, 150_000]


def test_gemini_mechanical_task_grows_output_within_model_limit(monkeypatch):
    capabilities.reset()
    limits = []
    configs = []
    responses = iter([
        SimpleNamespace(
            text="partial",
            candidates=[SimpleNamespace(finish_reason="MAX_TOKENS")],
            usage_metadata=None,
        ),
        SimpleNamespace(
            text="complete",
            candidates=[SimpleNamespace(finish_reason="STOP")],
            usage_metadata=None,
        ),
    ])

    def generate_content(**kwargs):
        limits.append(kwargs["config"].max_output_tokens)
        return next(responses)

    monkeypatch.setattr(
        analyzer, "_get_client",
        lambda: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
    )
    monkeypatch.setattr(analyzer, "_model", lambda: "gemini-2.5-flash")
    monkeypatch.setattr(analyzer, "resolve_limits", lambda _: {
        "known": True, "output_limit": 10,
    })

    def config(json_mode, max_output_tokens, level, timeout=0, thinking="off"):
        configs.append((max_output_tokens, level))
        return SimpleNamespace(max_output_tokens=max_output_tokens)

    monkeypatch.setattr(analyzer, "_config", config)
    with diagnostics.task("title_profile"):
        assert analyzer._gemini_analyze("prompt", max_output_tokens=5) == "complete"
    assert limits == [5, 10]
    assert configs == [(5, 0), (10, 0)]


def test_gemini_remembers_mechanical_task_setting_refusal(monkeypatch):
    capabilities.reset()
    levels = []
    requests = 0

    def generate_content(**kwargs):
        nonlocal requests
        requests += 1
        levels.append(kwargs["config"].level)
        if requests == 1:
            raise RuntimeError("INVALID_ARGUMENT: thinking budget is not supported")
        return SimpleNamespace(
            text="done",
            candidates=[SimpleNamespace(finish_reason="STOP")],
            usage_metadata=None,
        )

    monkeypatch.setattr(
        analyzer, "_get_client",
        lambda: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
    )
    monkeypatch.setattr(analyzer, "_model", lambda: "gemini-2.5-flash")
    monkeypatch.setattr(analyzer, "_config", lambda j, t, level, timeout=0, thinking="off":
                        SimpleNamespace(level=level))
    with diagnostics.task("title_profile"):
        assert analyzer._gemini_analyze("prompt") == "done"
        assert analyzer._gemini_analyze("prompt") == "done"
    assert levels == [0, 1, 1]
    assert capabilities.learned(("gemini", "", "gemini-2.5-flash"))["thinking_required"] is True
