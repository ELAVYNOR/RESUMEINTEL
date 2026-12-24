# tests/test_stage5_improvement.py
"""Stage 5 exit gate: bounded improvement and best-draft selection (model mocked)."""
import json

import pytest

from backend.ai import resume_optimizer as ro
from tests.fake_model import ANSWERS
from tests.test_stage2_matching import JOBS, candidate  # noqa: F401
from tests.test_stage3_writing import use

BETTER = "Trained a Scikit-learn classifier that flags unusual return requests for manual review"
FAKE = "Trained a classifier that raised detection accuracy by 40 percent for review teams"


def lines(data):
    return [i for i in data["items"] if ".bullet." in i["item_id"]]


def reviewer(score_for, rationale="Bullet is vague"):
    def answer(data):
        result = ANSWERS["_review"](data)
        score = score_for(data)
        result["dimensions"] = {k: score for k in result["dimensions"]}
        if score < 90:
            result["findings"] = [{
                "severity": "major", "category": "presentation", "item_id": lines(data)[0]["item_id"],
                "rationale": rationale, "action": "Name the method."}]
        return result
    return answer


def edit(*texts):
    queue = list(texts)

    def answer(data):
        text = queue.pop(0) if len(queue) > 1 else queue[0]
        item = lines(data)[0]
        return {"revision_plan": [{"item_id": item["item_id"], "decision": "accept", "reason": "x"}],
                "patches": [{"item_id": item["item_id"], "op": "replace", "text": text,
                             "evidence_ids": item["evidence_ids"], "reason": "more specific"}]}
    return answer


@pytest.fixture(autouse=True)
def base_review():
    ANSWERS["_review"] = ANSWERS["hr_review"]
    yield
    ANSWERS.pop("_review")


def has_better(data):
    return 95 if any(i["text"] == BETTER for i in data["items"]) else 70


def run(monkeypatch, **override):
    use(monkeypatch, **override)
    return ro.optimize_resume(JOBS["backend"])


def test_rejection_leads_to_a_better_draft(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(has_better), draft_revision=edit(BETTER))
    assert result["projects"][0]["highlights"][0] == BETTER
    # The job also asks for REST API, a real gap, so the ATS target stays out of reach.
    assert result["draft"]["parent_id"]
    assert result["run"]["stopping_reason"] == "no_actionable_findings"
    assert result["run"]["iterations"] == 1 and result["review"]["drafts_compared"] == 2
    assert result["draft"]["status"] == "optimized"


def test_unchanged_draft_stops(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(lambda d: 70))
    assert result["run"]["stopping_reason"] == "no_valid_change"
    assert result["run"]["iterations"] == 1


def test_oscillation_stops(candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RESUME_MAX_IMPROVEMENTS", "5")
    original = "Trained a classifier that flags unusual return requests for manual review"
    scores = iter([70, 80, 85, 88, 89, 89])
    result = run(monkeypatch, hr_review=reviewer(lambda d: next(scores)),
                 draft_revision=edit(BETTER, original))
    assert result["run"]["stopping_reason"] == "repeated_draft"


def test_budget_is_enforced(candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RESUME_MAX_IMPROVEMENTS", "0")
    result = run(monkeypatch, hr_review=reviewer(lambda d: 70))
    assert result["run"]["stopping_reason"] == "iteration_budget_exhausted"
    assert result["run"]["iterations"] == 0


def test_score_regression_keeps_the_best_draft(candidate, monkeypatch):  # noqa: F811
    worse = reviewer(lambda d: 40 if any(i["text"] == BETTER for i in d["items"]) else 75)
    result = run(monkeypatch, hr_review=worse, draft_revision=edit(BETTER))
    assert result["run"]["stopping_reason"] == "no_improvement"
    assert BETTER not in json.dumps(result["draft"])
    assert result["review"]["scores"]["hr"] == 75


def test_fabricated_edit_is_rejected(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(lambda d: 70), draft_revision=edit(FAKE))
    assert "40 percent" not in json.dumps(result["draft"])
    assert result["run"]["history"][0]["rejected"]


def test_timeout_during_revision_keeps_the_draft(candidate, monkeypatch):  # noqa: F811
    def down(data):
        raise TimeoutError("down")

    result = run(monkeypatch, hr_review=reviewer(lambda d: 70), draft_revision=down)
    assert result["run"]["stopping_reason"] == "model_unavailable"
    assert result["draft"]["status"] == "partial" and result["projects"]


def test_genuine_gap_does_not_trigger_rewrites(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch)
    assert result["run"]["iterations"] == 0
    assert result["run"]["stopping_reason"] == "no_actionable_findings"
    assert any(f["category"] == "candidate_gap" for f in result["review"]["findings"])


def test_targets_met_needs_no_extra_calls(candidate, monkeypatch):  # noqa: F811
    use(monkeypatch)
    result = ro.optimize_resume("Intern. Required: Python, FastAPI, PostgreSQL. Preferred: Docker. x")
    assert result["run"]["stopping_reason"] == "targets_met" and result["run"]["iterations"] == 0


def test_conflicting_reviewers_still_stop(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(lambda d: 60),
                 technical_review=reviewer(lambda d: 100), draft_revision=edit(BETTER))
    assert result["run"]["stopping_reason"] == "no_improvement"


def test_all_drafts_invalid_restores_saved_wording(candidate, monkeypatch):  # noqa: F811
    def reject(data):
        return {"claims": [{"item_id": "summary", "verdict": "unsupported",
                            "rationale": "not proven"}], "findings": []}

    result = run(monkeypatch, draft_audit=reject)
    assert result["summary"] == "Saved summary text written by the candidate."
    assert result["draft"]["status"] == "partial" and not ro._cache
