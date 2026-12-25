import json
import threading
import time

import httpx
import pytest

from backend.ai import analyzer, diagnostics, openrouter_client as router, progress
from backend.ai.runs import Run
from backend.qito import capabilities, errors
from backend.qito.response_cache import ResponseCache, request_key
from backend.qito.resume_context import optimize_prompt
from backend.qito.semantic_context import shortlist


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    capabilities.reset()
    monkeypatch.setattr(router, "is_production", lambda: False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "future/unknown-model")
    yield
    capabilities.reset()


def _ok(content="done", finish="stop", usage=None):
    body = {"choices": [{"message": {"content": content}, "finish_reason": finish}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


def _use(monkeypatch, handler):
    monkeypatch.setattr(router, "_transport", httpx.MockTransport(handler))


def test_lossless_transform_keeps_values():
    value = {"code": "def f():\n    return '  <x>  '", "id": "e1"}
    block = json.dumps(value, indent=1).replace("<", "\\u003c")
    prompt = f"## TRUSTED INSTRUCTIONS\nTask: t\n\n## TASK DATA\n<data>\n{block}\n</data>"
    out = optimize_prompt(prompt).prompt
    assert json.loads(out.split("<data>\n")[1].split("\n</data>")[0]) == value


def test_shortlist_keeps_qualifications():
    data = {
        "requirements": [{"id": "r"}],
        "evidence": [{"id": "a"}, {"id": "b"}, {"id": "c", "type": "education"}],
        "retrieval_hints": {"r": ["a"]},
    }
    assert [row["id"] for row in shortlist(data)["evidence"]] == ["a", "c"]


def test_cache_key_isolates_task_schema_and_settings():
    base = request_key("p", "meta", "m", 1, task="hr_review", schema={"a": 1})
    assert base != request_key("p", "meta", "m", 1, task="ats_review", schema={"a": 1})
    assert base != request_key("p", "meta", "m", 1, task="hr_review", schema={"a": 2})
    assert base != request_key("p", "meta", "m", 1, task="hr_review", schema={"a": 1},
                               settings=(("effort", "high"),))


def test_concurrent_identical_requests_make_one_call():
    cache, calls, results = ResponseCache(), [], []

    def produce():
        calls.append(1)
        time.sleep(0.2)
        return {"x": 1}

    threads = [
        threading.Thread(target=lambda: results.append(cache.run_once("k", produce)[0]))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1 and results == [{"x": 1}] * 4


@pytest.mark.parametrize("failure", [RuntimeError, progress.Canceled])
def test_failed_leader_is_not_cached(failure):
    cache = ResponseCache()

    def fail():
        raise failure()

    with pytest.raises(failure):
        cache.run_once("k", fail)
    assert cache.run_once("k", lambda: {"x": 2}) == ({"x": 2}, False)


def test_waiter_can_be_canceled():
    cache, release = ResponseCache(), threading.Event()
    leader = threading.Thread(target=cache.run_once, args=("k", lambda: release.wait(2)))
    leader.start()
    time.sleep(0.05)

    def cancel():
        if threading.current_thread() is threading.main_thread():
            raise progress.Canceled()

    try:
        with pytest.raises(progress.Canceled):
            cache.run_once("k", lambda: 1, cancel)
    finally:
        release.set()
        leader.join()


def test_model_is_locked_for_unknown_model(monkeypatch):
    models = []

    def handler(request):
        body = json.loads(request.content)
        models.append((body["model"], body["provider"], "models" in body))
        return _ok()

    _use(monkeypatch, handler)
    assert router.openrouter_generate("p") == "done"
    assert models == [("future/unknown-model", {"allow_fallbacks": False}, False)]


def test_metadata_omits_unsupported_settings_and_clamps(monkeypatch):
    catalog = {
        "data": [{
            "id": "future/unknown-model",
            "supported_parameters": ["max_tokens"],
            "top_provider": {"max_completion_tokens": 500},
        }]
    }
    capabilities.fetch_openrouter(
        router.DEFAULT_BASE, httpx.MockTransport(lambda _: httpx.Response(200, json=catalog))
    )
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return _ok()

    _use(monkeypatch, handler)
    router.openrouter_generate("p", max_output_tokens=4000)
    assert "reasoning" not in bodies[0] and bodies[0]["max_tokens"] == 500


def test_refused_setting_is_remembered(monkeypatch):
    monkeypatch.setenv("OPENROUTER_REASONING_EFFORT", "low")
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        refusal = {"error": {"message": "Unsupported parameter: 'reasoning'"}}
        return httpx.Response(400, json=refusal) if "reasoning" in body else _ok()

    _use(monkeypatch, handler)
    router.openrouter_generate("p")
    router.openrouter_generate("p")
    assert len(bodies) == 3


def test_rate_limit_honors_retry_after(monkeypatch):
    responses = iter([httpx.Response(429, headers={"Retry-After": "0"}), _ok()])
    _use(monkeypatch, lambda _: next(responses))
    assert router.openrouter_generate("p") == "done"


@pytest.mark.parametrize(
    ("status", "kind"), [(401, "authentication"), (402, "quota")]
)
def test_permanent_failures_are_not_retried(monkeypatch, status, kind):
    calls = []
    _use(monkeypatch, lambda request: calls.append(request) or httpx.Response(status))
    with pytest.raises(errors.ProviderError) as caught:
        router.openrouter_generate("p")
    assert caught.value.kind == kind and len(calls) == 1


def test_rate_limit_without_retry_after_is_retried(monkeypatch):
    responses = iter([
        httpx.Response(429),
        _ok(),
    ])
    calls = []
    _use(monkeypatch, lambda request: calls.append(request) or next(responses))
    monkeypatch.setattr(router.budget, "retry_sleep", lambda _: None)
    assert router.openrouter_generate("p") == "done"
    assert len(calls) == 2


def test_truncation_is_never_success(monkeypatch):
    monkeypatch.setattr(router, "TOKEN_CAP", 10)
    _use(monkeypatch, lambda _: _ok("{", "length"))
    with pytest.raises(errors.TruncationError):
        router.openrouter_generate("p", max_output_tokens=10)


def test_missing_usage_is_unknown_and_timings_are_recorded(monkeypatch):
    _use(monkeypatch, lambda _: _ok())
    run = Run("owner", "request")
    progress.bind(run)
    try:
        with diagnostics.run() as data, analyzer.use_provider("openrouter"):
            analyzer.analyze("p")
    finally:
        progress.bind(None)
    view = run.view()["qito"]
    assert view["input_reports"] == 0 and view["total_reports"] == 0
    assert data["usage"][0]["input"] is None
    assert {"optimization", "provider_dispatch", "response_parsing"} <= set(view["timings_ms"])


def test_reasoning_is_not_added_to_total(monkeypatch):
    usage_data = {
        "prompt_tokens": 5,
        "completion_tokens": 7,
        "completion_tokens_details": {"reasoning_tokens": 4},
    }
    _use(monkeypatch, lambda _: _ok(usage=usage_data))
    run = Run("owner", "request")
    progress.bind(run)
    try:
        with analyzer.use_provider("openrouter"):
            analyzer.analyze("p")
    finally:
        progress.bind(None)
    assert run.view()["qito"]["total"] == 12
