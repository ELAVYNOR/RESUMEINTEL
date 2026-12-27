# ======================================================================
# from test_qito_api_stage1.py
# ======================================================================
from types import SimpleNamespace
import pytest
from backend.qito.gateway import execute
from backend.qito.engine import QitoEngine

@pytest.mark.parametrize("provider", ["gemini", "meta", "openrouter"])
def test_api_gateway(provider, monkeypatch):
    monkeypatch.delenv("LLM_FALLBACK", raising=False)
    calls = []
    def send(name, prompt, json_mode, max_output_tokens, **extra):
        calls.append((name, prompt, json_mode, max_output_tokens, extra))
        return "{}"
    class Exhausted(Exception): pass
    noop = lambda *a: None
    result = execute("exact evidence", json_mode=True, max_output_tokens=321, image=b"png",
        active_provider=lambda: provider, run_provider=send, supports_vision=lambda p: True,
        is_production=lambda: False, providers=("gemini", "meta", "openrouter"),
        budget=SimpleNamespace(reserve=noop, BudgetExhausted=Exhausted),
        diagnostics=SimpleNamespace(current_task=lambda: "test", call=noop, model_error=noop),
        progress=SimpleNamespace(check=noop))
    assert result == "{}"
    assert calls == [(provider, "exact evidence", True, 321, {"image": b"png"})]

def test_original_optimizer_import():
    engine = QitoEngine()
    result = engine.optimize(messages=[{"role":"user", "content":"Write a resume."}], model="test", provider="openrouter")
    assert result.messages[0]["content"] == "Write a resume."


# ======================================================================
# from test_qito_api_stage2.py
# ======================================================================
import json
from types import SimpleNamespace

from backend.qito.gateway import execute
from backend.qito.resume_context import optimize_prompt


def prompt(value):
    return (
        "## TRUSTED INSTRUCTIONS\nKeep all facts.\n## OUTPUT SCHEMA\n{}\n<data>\n"
        + json.dumps(value, indent=2, ensure_ascii=False).replace("<", "\\u003c")
        + "\n</data>\n## REQUEST\nWrite."
    )


def test_lossless():
    value = {
        "evidence": [{"id": "E1", "text": "Python  3.14 <data>\n हिंदी", "count": 0}],
        "empty": None,
    }
    original = prompt(value)
    result = optimize_prompt(original)
    assert result.changed
    assert result.optimized_tokens < result.original_tokens
    assert json.loads(result.prompt.split("<data>\n")[1].split("\n</data>")[0]) == value
    assert result.prompt.split("<data>\n")[0] == original.split("<data>\n")[0]
    assert result.prompt.split("\n</data>")[1] == original.split("\n</data>")[1]


def test_free_text():
    assert optimize_prompt("exact evidence").prompt == "exact evidence"


def test_disabled(monkeypatch):
    monkeypatch.setenv("QITO_RESUME_OPTIMIZE", "0")
    original = prompt({"a": [1, 2, 3]})
    assert optimize_prompt(original).prompt == original


def test_duplicate_keys():
    original = '## TRUSTED INSTRUCTIONS\n<data>\n{"a": 1, "a": 2}\n</data>'
    assert optimize_prompt(original).prompt == original


def test_nonfinite():
    original = prompt({"a": float("nan")})
    assert optimize_prompt(original).prompt == original


def test_multiple_blocks():
    original = prompt({"a": 1}) + "\n<data>\n{}\n</data>"
    assert optimize_prompt(original).prompt == original


def test_output_schema_is_compacted_without_changing_its_value():
    schema = {
        "type": "object",
        "properties": {
            "matching_skills": {"type": "array", "items": {"type": "string"}},
            "missing_skills": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["matching_skills", "missing_skills"],
    }
    original = (
        "## TRUSTED INSTRUCTIONS\nKeep facts.\n## OUTPUT SCHEMA\n"
        + json.dumps(schema, indent=2)
        + "\n\n## REQUEST\nReturn JSON."
    )
    result = optimize_prompt(original)
    assert result.changed
    compacted = result.prompt.split("## OUTPUT SCHEMA\n", 1)[1].split("\n\n## REQUEST", 1)[0]
    assert json.loads(compacted) == schema


def test_composer_rationale_rule_is_shortened_without_rewriting_candidate_data():
    rule = "Put concise evidence-linked rationales in the fields that exist for them."
    data = {"rationale": rule}
    original = (
        f"## TRUSTED INSTRUCTIONS\n{rule}\n\n## TASK DATA\n"
        f"<data>\n{json.dumps(data, indent=1)}\n</data>"
    )
    result = optimize_prompt(original)

    assert result.changed
    assert "Use brief evidence-linked rationales; no repetition." in result.prompt
    assert rule in result.prompt
    compacted_data = result.prompt.split("<data>\n", 1)[1].split("\n</data>", 1)[0]
    assert json.loads(compacted_data) == data


def test_gateway_sends_optimized_prompt_and_records_counts(monkeypatch):
    original = prompt({"evidence": ["fact"] * 100})
    calls = []
    notes = []

    def send(name, actual_prompt, json_mode, max_output_tokens, **extra):
        calls.append(actual_prompt)
        return "ok"

    noop = lambda *args: None
    diagnostics = SimpleNamespace(
        current_task=lambda: "test",
        call=noop,
        model_error=noop,
        note=lambda kind, detail: notes.append((kind, detail)),
    )
    result = execute(
        original,
        active_provider=lambda: "gemini",
        run_provider=send,
        supports_vision=lambda _: True,
        is_production=lambda: True,
        providers=("gemini",),
        budget=SimpleNamespace(reserve=noop, BudgetExhausted=type("BudgetExhausted", (Exception,), {})),
        diagnostics=diagnostics,
        progress=SimpleNamespace(check=noop),
    )

    assert result == "ok"
    assert len(calls) == 1
    assert calls[0] != original
    assert notes[0][0] == "qito_optimization"
    assert notes[0][1]["changed"] is True
    assert notes[0][1]["estimated_optimized_input_tokens"] < notes[0][1]["estimated_original_input_tokens"]


# ======================================================================
# from test_qito_live_trace.py
# ======================================================================
from types import SimpleNamespace

from backend.ai import progress
from backend.ai.runs import Run
from backend.qito.live_trace import dispatch, scope, usage
from backend.qito.resume_context import Optimization
from backend.qito.gateway import execute


def test_trace_retries_and_missing_usage():
    run = Run("owner", "request")
    progress.bind(run)
    try:
        with scope("meta", "review", Optimization("x", 100, 80, True), None):
            dispatch()
            dispatch()
            usage("meta", 85, None)
        qito = run.view()["qito"]
        assert (qito["dispatches"], qito["before"], qito["after"]) == (2, 200, 160)
        assert (qito["input"], qito["input_reports"], qito["output_reports"]) == (85, 1, 0)
        assert len(qito["trace"]) == 3
    finally:
        progress.bind(None)


def test_gateway_scopes_provider_dispatch_and_usage():
    run = Run("owner", "request")
    progress.bind(run)
    try:
        def send(provider, prompt, json_mode, max_output_tokens, **extra):
            dispatch()
            usage(provider, 19, None)
            return "answer"

        noop = lambda *args: None
        result = execute(
            "plain prompt",
            active_provider=lambda: "meta",
            run_provider=send,
            supports_vision=lambda _: True,
            is_production=lambda: True,
            providers=("meta",),
            budget=SimpleNamespace(
                reserve=noop,
                BudgetExhausted=type("BudgetExhausted", (Exception,), {}),
            ),
            diagnostics=SimpleNamespace(
                current_task=lambda: "analysis",
                call=noop,
                model_error=noop,
            ),
            progress=progress,
        )

        qito = run.view()["qito"]
        assert result == "answer"
        assert (qito["dispatches"], qito["before"], qito["after"]) == (1, 4, 4)
        assert (qito["input"], qito["input_reports"], qito["output_reports"]) == (19, 1, 0)
    finally:
        progress.bind(None)


# ======================================================================
# from test_qito_usage_totals.py
# ======================================================================
from backend.ai import progress
from backend.ai.runs import Run
from backend.qito.live_trace import dispatch, scope, usage
from backend.qito.resume_context import Optimization


def test_totals_reasoning_and_missing_reports():
    run = Run("owner", "request")
    progress.bind(run)
    try:
        with scope("openrouter", "job", Optimization("x", 100, 80, True), None):
            dispatch()
            usage("openrouter", 1208, 8000, total=9208, reasoning=4567, model="future/model")
            dispatch()
            usage("openrouter", 1208, 3000)
            dispatch()
            usage("openrouter", None, None)
        qito = run.view()["qito"]
        assert qito["total"] == 13416
        assert qito["total_reports"] == 2
        assert qito["reasoning"] == 4567
        assert qito["reasoning_reports"] == 1
        assert qito["trace"][1]["model"] == "future/model"
    finally:
        progress.bind(None)
