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
