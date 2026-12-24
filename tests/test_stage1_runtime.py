# tests/test_stage1_runtime.py
"""Stage 1: provider contract, cache, diagnostics. The provider is mocked."""
import json

import pytest

from backend.ai import analyzer, contracts, diagnostics, llm
from backend.ai import resume_optimizer as ro
from backend.ai.json_contract import ContractError, parse_object

GOOD = json.dumps({"score": "85%"})


def fake(*answers):
    queue = list(answers)

    def analyze(prompt, json_mode=False, max_output_tokens=1200):
        value = queue.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    return analyze


@pytest.mark.parametrize("text", [
    "no json", '{"a": 1, "a": 2}', '{"a": NaN}', '{"a": 1e999}', '{"a": }'])
def test_strict_parsing(text):
    with pytest.raises(ContractError):
        parse_object(text)


def test_malformed_answer_is_repaired_once(monkeypatch):
    monkeypatch.setattr(analyzer, "analyze", fake("oops", GOOD))
    with diagnostics.run():
        assert llm.generate_json("project_score", "x") == {"score": "85%"}
        assert len(diagnostics.snapshot()["validation_failures"]) == 1


def test_repair_is_bounded(monkeypatch):
    monkeypatch.setattr(analyzer, "analyze", fake("oops", '{"reason": "no score"}', GOOD))
    with pytest.raises(ContractError):
        llm.generate_json("project_score", "x")


def test_invalid_enum_is_rejected(monkeypatch):
    bad = json.dumps({"role": "", "experience": "", "skills": [], "inferred_skills": [],
                      "needed_categories": ["magic"], "keywords": [], "responsibilities": []})
    monkeypatch.setattr(analyzer, "analyze", fake(bad, bad))
    with pytest.raises(ContractError):
        llm.generate_json("job_analysis", "x")


def test_timeout_is_recorded_without_the_prompt(monkeypatch):
    def boom(*args):
        raise TimeoutError("timed out")

    monkeypatch.delenv("LLM_FALLBACK", raising=False)
    monkeypatch.setattr(analyzer, "_run_provider", boom)
    with diagnostics.run():
        with pytest.raises(TimeoutError):
            analyzer.analyze("SECRET-PROMPT")
        report = diagnostics.snapshot()
    assert report["model_errors"][0]["type"] == "TimeoutError"
    assert "SECRET-PROMPT" not in json.dumps(report)


class FakeGraph:
    def __init__(self, with_fallback=False):
        self.calls = 0
        self.with_fallback = with_fallback

    def invoke(self, state):
        self.calls += 1
        if self.with_fallback:
            diagnostics.fallback("summary", "test")
        keys = ("analysis", "skill_match", "project_ranking", "projects", "ats_score")
        return {**{k: {} for k in keys}, "summary": str(self.calls), "telemetry": {}}


@pytest.fixture
def graph(monkeypatch):
    stamp = {"user": "u1", "model": "m1", "data": 1.0}
    fake_graph = FakeGraph()
    ro._cache.clear()
    monkeypatch.setattr(ro, "_OPTIMIZER_GRAPH", fake_graph)
    monkeypatch.setattr(ro, "_data_stamp", lambda: stamp["data"])
    monkeypatch.setattr(ro.docstore, "user_tag", lambda: stamp["user"])
    monkeypatch.setattr(ro, "generation_stamp", lambda: (stamp["model"],))
    return fake_graph, stamp


def test_cache_hit_is_recorded_and_copied(graph):
    fake_graph, _ = graph
    first = ro.optimize_resume("job")
    first["summary"] = "changed by caller"
    with diagnostics.run():
        assert ro.optimize_resume("job")["summary"] == "1"
        assert diagnostics.snapshot()["cache_hits"] == ["optimizer"]
    assert fake_graph.calls == 1


@pytest.mark.parametrize("key, value", [("model", "m2"), ("data", 2.0), ("user", "u2")])
def test_cache_is_invalidated_and_user_scoped(graph, key, value):
    fake_graph, stamp = graph
    ro.optimize_resume("job")
    stamp[key] = value
    ro.optimize_resume("job")
    assert fake_graph.calls == 2


def test_job_and_profile_type_are_part_of_the_key(graph):
    fake_graph, _ = graph
    ro.optimize_resume("job")
    ro.optimize_resume("another job")
    ro.optimize_resume("job", "experienced")
    assert fake_graph.calls == 3


def test_fallback_result_is_labelled_and_not_cached(graph):
    fake_graph, _ = graph
    fake_graph.with_fallback = True
    ro.optimize_resume("job")
    assert diagnostics.last_status() == "fallback"
    ro.optimize_resume("job")
    assert fake_graph.calls == 2


def test_contracts_reject_unknown_fields_and_ids():
    base = dict(run_id="r", provenance="test", status="optimized")
    with pytest.raises(ValueError):
        contracts.MatchReport(**base, matches=[], surprise=1)
    report = contracts.MatchReport(**base, matches=[contracts.Match(
        requirement_id="R1", evidence_ids=["E9"], match_type="direct", rationale="x")])
    with pytest.raises(ValueError, match="E9"):
        contracts.check_references(report, {"R1"}, {"E1"})


def test_existing_routes_are_still_there():
    from backend.main import app

    paths = set(app.openapi()["paths"])
    expected = {"/generate", "/generate/title", "/generate/default", "/ai/providers",
                "/ai/optimize-resume", "/ai/ats-score", "/ai/skill-preview",
                "/ai/rewrite-projects", "/ai/generate-summary", "/ai/project-rank",
                "/ai/skill-match", "/ai/job-description/analyze"}
    assert expected <= paths
