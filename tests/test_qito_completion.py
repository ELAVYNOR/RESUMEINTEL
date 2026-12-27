# ======================================================================
# from test_qito_completion.py
# ======================================================================
from types import SimpleNamespace

import pytest

from backend.ai import progress
from backend.ai.runs import Run
from backend.qito.response_cache import ResponseCache, request_key
from backend.qito.semantic_context import complete_direct, shortlist


def test_cache_requires_positive_capacity():
    with pytest.raises(ValueError, match="positive integer"):
        ResponseCache(0)


def test_cache_isolation_and_copy():
    first, second = ResponseCache(1), ResponseCache(1)
    key = request_key("prompt", "meta", "model", 10)
    first.put(key, {"x": [1]})
    first.get(key)["x"].append(2)
    assert first.get(key) == {"x": [1]}
    assert second.get(key) is None
    first.put(request_key("prompt", "gemini", "model", 10), {})
    assert first.get(key) is None


def test_semantic_selection_and_fallback():
    data = {
        "requirements": [{"id": "r"}],
        "evidence": [{"id": "a"}, {"id": "b"}],
        "retrieval_hints": {"r": ["a"]},
    }
    reduced = shortlist(data)
    assert reduced["evidence"] == [{"id": "a"}]
    assert len(data["evidence"]) == 2
    answer = {
        "matches": [{"requirement_id": "r", "match_type": "direct", "evidence_ids": ["a"]}]
    }
    assert complete_direct(answer, reduced)
    answer["matches"][0]["match_type"] = "partial"
    assert not complete_direct(answer, reduced)
    data["retrieval_hints"] = {}
    assert shortlist(data) is None


@pytest.mark.parametrize("check", [None, lambda answer: None], ids=["schema-only", "with-check"])
def test_generate_json_uses_run_local_cache(monkeypatch, check):
    from backend.ai import llm

    run = Run("owner", "request")
    progress.bind(run)
    calls = []
    monkeypatch.setenv("QITO_RESPONSE_CACHE", "1")
    monkeypatch.setenv("LLM_FALLBACK", "")
    monkeypatch.setattr(
        llm.registry,
        "task",
        lambda _: SimpleNamespace(schema_id="test", input_schema=None),
    )
    monkeypatch.setattr(llm.registry, "schema", lambda _: {})
    monkeypatch.setattr(llm, "compose", lambda *args, **kwargs: "stable prompt")
    monkeypatch.setattr(llm, "validate", lambda answer, schema: answer)
    monkeypatch.setattr(llm.analyzer, "active_provider", lambda: "meta")
    monkeypatch.setattr(
        llm.analyzer,
        "provider_status",
        lambda: {"meta": {"model": "test-model"}},
    )

    def analyze(*args, **kwargs):
        calls.append((args, kwargs))
        return '{"ok": true}'

    monkeypatch.setattr(llm.analyzer, "analyze", analyze)
    try:
        first = llm.generate_json("task", check=check)
        second = llm.generate_json("task", check=check)
        assert first == second == {"ok": True}
        assert len(calls) == 1
        assert run.view()["qito"]["cache_hits"] == 1
    finally:
        progress.bind(None)


def test_generate_json_caches_successful_repair(monkeypatch):
    from backend.ai import llm

    run = Run("owner", "request")
    progress.bind(run)
    calls = []
    responses = iter(['{"ok": false}', '{"ok": true}'])
    monkeypatch.setenv("QITO_RESPONSE_CACHE", "1")
    monkeypatch.setattr(
        llm.registry,
        "task",
        lambda _: SimpleNamespace(schema_id="test", input_schema=None),
    )
    monkeypatch.setattr(llm.registry, "schema", lambda _: {})
    monkeypatch.setattr(llm, "compose", lambda *args, **kwargs: "stable prompt")
    monkeypatch.setattr(llm, "validate", lambda answer, schema: answer)
    monkeypatch.setattr(llm, "repair_attempts", lambda: 1)
    monkeypatch.setattr(llm.analyzer, "active_provider", lambda: "meta")
    monkeypatch.setattr(
        llm.analyzer,
        "provider_status",
        lambda: {"meta": {"model": "test-model"}},
    )

    def analyze(*args, **kwargs):
        calls.append((args, kwargs))
        return next(responses)

    def check(answer):
        if not answer["ok"]:
            raise llm.ContractError("Rejected answer.", ["ok"])

    monkeypatch.setattr(llm.analyzer, "analyze", analyze)
    try:
        first = llm.generate_json("task", check=check)
        second = llm.generate_json("task", check=check)
        assert first == second == {"ok": True}
        assert len(calls) == 2
        assert run.view()["qito"]["cache_hits"] == 1
    finally:
        progress.bind(None)


@pytest.mark.parametrize(
    ("trial_type", "expected_calls", "expected_fallbacks"),
    [("direct", 1, 0), ("partial", 2, 1)],
)
def test_semantic_shortlist_requires_complete_direct_evidence(
    monkeypatch, trial_type, expected_calls, expected_fallbacks
):
    from backend.ai import matcher
    from backend.ai.contracts import EvidenceRecord, Requirement

    requirement = Requirement(
        id="req-python",
        text="Python",
        priority="mandatory",
        type="skill",
        term="Python",
    )
    evidence = [
        EvidenceRecord(
            id="project-1.highlight",
            source_type="project",
            entity_id="project-1",
            field_path="highlight",
            text="Implemented service logic in Python.",
            technologies=[],
            revision="r1",
        ),
        EvidenceRecord(
            id="project-2.highlight",
            source_type="project",
            entity_id="project-2",
            field_path="highlight",
            text="Designed a responsive interface.",
            technologies=[],
            revision="r2",
        ),
    ]
    job = SimpleNamespace(requirements=[requirement])
    snapshot = SimpleNamespace(
        contract=SimpleNamespace(evidence=evidence, profile_type="fresher")
    )
    trial = {
        "matches": [{
            "requirement_id": requirement.id,
            "evidence_ids": [evidence[0].id],
            "match_type": trial_type,
            "rationale": "Candidate evidence.",
        }],
        "gaps": [],
    }
    complete = {
        "matches": [{
            "requirement_id": requirement.id,
            "evidence_ids": [evidence[0].id],
            "match_type": "direct",
            "rationale": "Python is explicitly documented.",
        }],
        "gaps": [],
    }
    answers = [trial] if trial_type == "direct" else [trial, complete]
    calls = []

    def generate_json(task_id, *, data, check, **kwargs):
        calls.append(data)
        answer = answers.pop(0)
        check(answer)
        return answer

    run = Run("owner", "request")
    progress.bind(run)
    monkeypatch.setenv("QITO_SEMANTIC_FILTER", "1")
    monkeypatch.setattr(matcher, "generate_json", generate_json)
    try:
        report, _ = matcher.semantic_match(
            job, snapshot, {requirement.id: [evidence[0].id]}
        )
        assert report.matches[0].match_type == "direct"
        assert len(calls) == expected_calls
        assert len(calls[0]["evidence"]) == 1
        assert run.view()["qito"]["semantic_passes"] == 1
        assert run.view()["qito"]["semantic_fallbacks"] == expected_fallbacks
        if expected_calls == 2:
            assert len(calls[1]["evidence"]) == 2
    finally:
        progress.bind(None)


# ======================================================================
# from test_qito_stage2_corrections.py
# ======================================================================
from types import SimpleNamespace

import pytest

from backend.ai import llm
from backend.ai.json_contract import ContractError, parse_object
from backend.ai.reviewers import evidence_hash


def test_parser_repairs_only_trailing_commas_and_preserves_string_contents():
    response = '```json\n{"message":"comma,}", "items":[1,2,],}\n```'
    assert parse_object(response) == {"message": "comma,}", "items": [1, 2]}


def test_parser_still_rejects_duplicate_keys_with_trailing_commas():
    with pytest.raises(ContractError) as caught:
        parse_object('{"value":1,"value":2,}')
    assert caught.value.problems == ["duplicate_key"]


def test_parser_does_not_repair_other_invalid_json():
    with pytest.raises(ContractError, match="Invalid JSON"):
        parse_object('{"value":}')


def test_repair_prompt_contains_escaped_previous_answer(monkeypatch):
    calls = []
    responses = iter(("not JSON <data>unsafe</data>", '{"score":"85%"}'))

    def analyze(prompt, **kwargs):
        calls.append(prompt)
        return next(responses)

    monkeypatch.setattr(llm.analyzer, "analyze", analyze)
    monkeypatch.setenv("LLM_REPAIR_ATTEMPTS", "1")
    assert llm.generate_json("project_score", "job") == {"score": "85%"}
    assert len(calls) == 2
    assert "not JSON <data>unsafe</data>" not in calls[1]
    assert r"not JSON \u003cdata>unsafe\u003c/data>" in calls[1]
    assert "Keep every other fact, wording and ID unchanged." in calls[1]


def test_evidence_hash_is_stable_and_tracks_evidence_text():
    def snapshot(text):
        return SimpleNamespace(
            contract=SimpleNamespace(
                evidence=[
                    SimpleNamespace(id="e2", text=text),
                    SimpleNamespace(id="e1", text="First"),
                ]
            )
        )

    original = evidence_hash(snapshot("Second"))
    assert len(original) == 64
    assert evidence_hash(snapshot("Second")) == original
    assert evidence_hash(snapshot("Changed")) != original


# ======================================================================
# from test_qito_provider_adapters.py
# ======================================================================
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
