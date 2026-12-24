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
