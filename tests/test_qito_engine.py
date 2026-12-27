# ======================================================================
# from test_qito_stage1_execution.py
# ======================================================================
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


@pytest.fixture()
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


@pytest.mark.usefixtures("clean")
def test_lossless_transform_keeps_values():
    value = {"code": "def f():\n    return '  <x>  '", "id": "e1"}
    block = json.dumps(value, indent=1).replace("<", "\\u003c")
    prompt = f"## TRUSTED INSTRUCTIONS\nTask: t\n\n## TASK DATA\n<data>\n{block}\n</data>"
    out = optimize_prompt(prompt).prompt
    assert json.loads(out.split("<data>\n")[1].split("\n</data>")[0]) == value


@pytest.mark.usefixtures("clean")
def test_shortlist_keeps_qualifications():
    data = {
        "requirements": [{"id": "r"}],
        "evidence": [{"id": "a"}, {"id": "b"}, {"id": "c", "type": "education"}],
        "retrieval_hints": {"r": ["a"]},
    }
    assert [row["id"] for row in shortlist(data)["evidence"]] == ["a", "c"]


@pytest.mark.usefixtures("clean")
def test_cache_key_isolates_task_schema_and_settings():
    base = request_key("p", "meta", "m", 1, task="hr_review", schema={"a": 1})
    assert base != request_key("p", "meta", "m", 1, task="ats_review", schema={"a": 1})
    assert base != request_key("p", "meta", "m", 1, task="hr_review", schema={"a": 2})
    assert base != request_key("p", "meta", "m", 1, task="hr_review", schema={"a": 1},
                               settings=(("effort", "high"),))


@pytest.mark.usefixtures("clean")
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


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("failure", [RuntimeError, progress.Canceled])
def test_failed_leader_is_not_cached(failure):
    cache = ResponseCache()

    def fail():
        raise failure()

    with pytest.raises(failure):
        cache.run_once("k", fail)
    assert cache.run_once("k", lambda: {"x": 2}) == ({"x": 2}, False)


@pytest.mark.usefixtures("clean")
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


@pytest.mark.usefixtures("clean")
def test_model_is_locked_for_unknown_model(monkeypatch):
    models = []

    def handler(request):
        body = json.loads(request.content)
        models.append((body["model"], body["provider"], "models" in body))
        return _ok()

    _use(monkeypatch, handler)
    assert router.openrouter_generate("p") == "done"
    assert models == [("future/unknown-model", {"allow_fallbacks": False}, False)]


@pytest.mark.usefixtures("clean")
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


@pytest.mark.usefixtures("clean")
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


@pytest.mark.usefixtures("clean")
def test_rate_limit_honors_retry_after(monkeypatch):
    responses = iter([httpx.Response(429, headers={"Retry-After": "0"}), _ok()])
    _use(monkeypatch, lambda _: next(responses))
    assert router.openrouter_generate("p") == "done"


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize(
    ("status", "kind"), [(401, "authentication"), (402, "quota")]
)
def test_permanent_failures_are_not_retried(monkeypatch, status, kind):
    calls = []
    _use(monkeypatch, lambda request: calls.append(request) or httpx.Response(status))
    with pytest.raises(errors.ProviderError) as caught:
        router.openrouter_generate("p")
    assert caught.value.kind == kind and len(calls) == 1


@pytest.mark.usefixtures("clean")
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


@pytest.mark.usefixtures("clean")
def test_truncation_is_never_success(monkeypatch):
    monkeypatch.setattr(router, "TOKEN_CAP", 10)
    _use(monkeypatch, lambda _: _ok("{", "length"))
    with pytest.raises(errors.TruncationError):
        router.openrouter_generate("p", max_output_tokens=10)


@pytest.mark.usefixtures("clean")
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


@pytest.mark.usefixtures("clean")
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


# ======================================================================
# from test_qito_stage1_correction.py
# ======================================================================
from backend.qito import capabilities, errors


def test_rate_limit_without_header_is_retryable_but_quota_is_not():
    assert errors.classify(429).retryable
    assert not errors.classify(429, "insufficient_quota").retryable


def test_model_metadata_requires_exact_model_match():
    import httpx

    capabilities.reset()
    try:
        catalog = {
            "data": [{
                "id": "a/b",
                "top_provider": {"max_completion_tokens": 100},
            }]
        }
        assert capabilities.fetch_openrouter(
            "https://example.test",
            httpx.MockTransport(lambda _: httpx.Response(200, json=catalog)),
        )
        assert capabilities.metadata("https://example.test", "a/b")["max_output"] == 100
        assert capabilities.metadata("https://example.test", "a/b:free") == {}
    finally:
        capabilities.reset()


def test_unknown_token_ceiling_does_not_clamp():
    assert capabilities.clamp(200_000, None) == 200_000
    assert capabilities.clamp(200_000, 10_000) == 10_000


# ======================================================================
# from test_qito_engine_safety.py
# ======================================================================
import asyncio
from types import SimpleNamespace

import pytest

from backend.qito.engine import QitoEngine
from backend.qito.policies import QitoConfig


def test_evidence_directory_rejects_parent_escape(tmp_path):
    scan_dir = tmp_path / "scan"
    scan_dir.mkdir()
    outside = scan_dir / ".." / "outside" / "evidence"
    workspace = SimpleNamespace(
        scan_id="scan-1",
        scan_dir=scan_dir,
        resolve_path=lambda _: outside,
    )
    engine = QitoEngine(QitoConfig(evidence_dir="", telemetry=False))

    with pytest.raises(ValueError, match="escapes"):
        engine.evidence_directory_for(workspace)
    assert not (tmp_path / "outside").exists()


def test_compact_session_uses_registered_or_injected_compactor():
    engine = QitoEngine(QitoConfig(telemetry=True))

    async def compact(session, **kwargs):
        return session == "test-session" and kwargs["force"]

    result = asyncio.run(engine.compact_session("test-session", model="model",
                                               force=True, compactor=compact))

    assert result is True
    assert engine.telemetry.compactions_applied == 1


# ======================================================================
# from test_qito_provider_lock.py
# ======================================================================
from types import SimpleNamespace

import pytest

from backend.ai import budget
from backend.qito.gateway import execute


@pytest.mark.parametrize("provider", ["gemini", "meta", "openrouter"])
def test_no_cross_provider(monkeypatch, provider):
    monkeypatch.setenv("LLM_FALLBACK", "gemini" if provider != "gemini" else "meta")
    calls = []

    def send(name, *args, **kwargs):
        calls.append(name)
        raise RuntimeError("failure")

    noop = lambda *args: None
    with pytest.raises(RuntimeError, match="failure"):
        execute(
            "prompt",
            active_provider=lambda: provider,
            run_provider=send,
            supports_vision=lambda _: True,
            is_production=lambda: False,
            providers=("gemini", "meta", "openrouter"),
            budget=SimpleNamespace(reserve=noop),
            diagnostics=SimpleNamespace(current_task=lambda: "test", model_error=noop),
            progress=SimpleNamespace(check=noop),
        )
    assert calls == [provider]


def test_no_cumulative_budget(monkeypatch):
    monkeypatch.setenv("RESUME_TIME_BUDGET_SECONDS", "1")
    monkeypatch.setenv("RESUME_MAX_MODEL_CALLS", "1")
    assert budget.available(100_000)
    assert budget.call_timeout(60) == 60
    assert budget.remaining_seconds() == float("inf")
