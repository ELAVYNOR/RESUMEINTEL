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
