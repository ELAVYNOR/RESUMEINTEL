# ======================================================================
# from test_stage4_reviews.py
# ======================================================================
# tests/test_stage4_reviews.py
"""Stage 4 exit gate: evidence audit and independent reviews (model mocked)."""
import json

import pytest

from backend.ai import ats_score, resume_optimizer as ro, reviewers
from backend.ai.analyzer import analyze_job, to_legacy_analysis
from backend.ai.matcher import semantic_match
from backend.ai.snapshot import build_snapshot
from tests.fake_model import ANSWERS, data_of, fake_analyze, task_of
from tests.test_matching import JOBS, candidate  # noqa: F401
from tests.test_writing import use  # noqa: F401


def prepare(job_text=JOBS["backend"]):
    draft = ro.optimize_resume(job_text)["draft"]
    snapshot = build_snapshot()
    job, extra = analyze_job(job_text)
    report, _ = semantic_match(job, snapshot, {})
    return draft, job, report, snapshot, to_legacy_analysis(job, extra)


def review(draft, job, report, snapshot, analysis):
    return reviewers.review_draft(draft, job, report, snapshot, analysis)


def problems(reports, severity="blocker"):
    return [f.rationale for r in reports.values() for f in r.findings if f.severity == severity]


def test_rubric_weights_total_100():
    assert all(sum(w.values()) == 100 for w in ats_score.RUBRICS.values())


def test_missing_dimension_is_unavailable_not_zero():
    assert ats_score.weighted_score({"relevance": 90}, "hr", set())[0] is None
    full = {k: 80 for k in ats_score.RUBRICS["hr"] if k != "experience"}
    assert ats_score.weighted_score(full, "hr", {"experience"})[0] == 80


def test_clean_draft_has_no_blockers(candidate):  # noqa: F811
    draft, job, report, snapshot, analysis = prepare()
    reports = review(draft, job, report, snapshot, analysis)
    assert not problems(reports)
    assert all(reports[n].score is not None for n in reviewers.SCORERS)
    hashes = {item.evidence_hash for item in reports.values()}
    assert len(hashes) == 1 and len(next(iter(hashes))) == 64
    assert reports["ats"].dimension_scores["mandatory_coverage"] < 100    # REST API gap


@pytest.mark.parametrize("change", ["metric", "skill", "date", "fact"])
def test_seeded_fabrications_are_blocked(candidate, change):  # noqa: F811
    draft, *rest = prepare()
    project = draft["projects"][0]
    if change == "metric":
        project["highlights"][0] = "Improved the classifier accuracy by 40 percent for reviewers"
    elif change == "skill":
        draft["skills"]["tools"] = draft["skills"]["tools"] + ["Kubernetes"]
    elif change == "date":
        draft["education"][0]["end_date"] = "2020"
    else:
        draft["summary"] += " Deployed SIEM tooling with 7 teams."
    assert problems(review(draft, *rest))


def test_audit_verdicts_block_or_accept(candidate, monkeypatch):  # noqa: F811
    draft, *rest = prepare()
    reworded = "Trained a model that marks odd return requests so people can check them"
    draft["projects"][0]["highlights"][0] = reworded

    def audit(verdict):
        def answer(data):
            item = next(i for i in data["items"] if i["text"] == reworded)
            return {"claims": [{"item_id": item["item_id"], "verdict": verdict,
                                "rationale": "audit"}], "findings": []}
        return answer

    use(monkeypatch, draft_audit=audit("paraphrase"))
    assert not problems(review(draft, *rest))
    use(monkeypatch, draft_audit=audit("contradicted"))
    assert problems(review(draft, *rest)) == ["audit"]


def test_generic_and_stuffed_wording_is_found(candidate):  # noqa: F811
    draft, *rest = prepare()
    draft["summary"] = "Hard working team player. " + "Python " * 8
    major = " ".join(problems(review(draft, *rest), "major"))
    assert "Generic wording" in major and "Repeated too often" in major


def test_reviewer_outage_gives_no_score(candidate, monkeypatch):  # noqa: F811
    def down(data):
        raise TimeoutError("down")

    use(monkeypatch, hr_review=down)
    result = ro.optimize_resume(JOBS["backend"])
    assert result["review"]["scores"]["hr"] is None
    assert result["review"]["review_status"]["hr"] == "failed"
    assert result["draft"]["status"] == "partial" and not ro._cache


def test_reviewers_are_independent_and_see_no_identity(candidate, monkeypatch):  # noqa: F811
    seen = {}
    fake = fake_analyze()

    def spy(prompt, *a, **k):
        if task_of(prompt) in ("ats_review", "hr_review", "technical_review"):
            seen[task_of(prompt)] = data_of(prompt)
        return fake(prompt)

    from backend.ai import analyzer
    monkeypatch.setattr(analyzer, "analyze", spy)
    ro.optimize_resume(JOBS["backend"])
    first, second, third = seen.values()
    assert first == second == third
    text = json.dumps(first)
    assert "test@example.com" not in text and "Candidate" not in text and "score" not in text


def test_repeatable_and_identity_free_ratings(candidate):  # noqa: F811
    first = ro.optimize_resume(JOBS["backend"])["review"]["scores"]
    candidate["profile"]["first_name"] = "Another"
    ro._cache.clear()
    assert ro.optimize_resume(JOBS["backend"])["review"]["scores"] == first


def test_public_review_hides_internal_ids(candidate):  # noqa: F811
    review_result = ro.optimize_resume(JOBS["backend"])["review"]
    text = json.dumps(review_result)
    assert "evidence_ids" not in text and ".bullet." not in text and "project-" not in text
    assert ANSWERS


# ======================================================================
# from test_stage5_improvement.py
# ======================================================================
# tests/test_stage5_improvement.py
"""Stage 5 exit gate: bounded improvement and best-draft selection (model mocked)."""
import json

import pytest

from backend.ai import resume_optimizer as ro
from tests.fake_model import ANSWERS
from tests.test_matching import JOBS, candidate  # noqa: F401
from tests.test_writing import use  # noqa: F401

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


@pytest.fixture()
def base_review():
    ANSWERS["_review"] = ANSWERS["hr_review"]
    yield
    ANSWERS.pop("_review")


def has_better(data):
    return 95 if any(i["text"] == BETTER for i in data["items"]) else 70


def run(monkeypatch, **override):
    use(monkeypatch, **override)
    return ro.optimize_resume(JOBS["backend"])


@pytest.mark.usefixtures("base_review")
def test_rejection_leads_to_a_better_draft(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(has_better), draft_revision=edit(BETTER))
    assert result["projects"][0]["highlights"][0] == BETTER
    # The job also asks for REST API, a real gap, so the ATS target stays out of reach.
    assert result["draft"]["parent_id"]
    assert result["run"]["stopping_reason"] == "no_actionable_findings"
    assert result["run"]["iterations"] == 1 and result["review"]["drafts_compared"] == 2
    assert result["draft"]["status"] == "optimized"


@pytest.mark.usefixtures("base_review")
def test_unchanged_draft_stops(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(lambda d: 70))
    assert result["run"]["stopping_reason"] == "no_valid_change"
    assert result["run"]["iterations"] == 1


@pytest.mark.usefixtures("base_review")
def test_oscillation_stops(candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RESUME_MAX_IMPROVEMENTS", "5")
    original = "Trained a classifier that flags unusual return requests for manual review"
    scores = iter([70, 80, 85, 88, 89, 89])
    result = run(monkeypatch, hr_review=reviewer(lambda d: next(scores)),
                 draft_revision=edit(BETTER, original))
    assert result["run"]["stopping_reason"] == "repeated_draft"


@pytest.mark.usefixtures("base_review")
def test_budget_is_enforced(candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RESUME_MAX_IMPROVEMENTS", "0")
    result = run(monkeypatch, hr_review=reviewer(lambda d: 70))
    assert result["run"]["stopping_reason"] == "iteration_budget_exhausted"
    assert result["run"]["iterations"] == 0


@pytest.mark.usefixtures("base_review")
def test_score_regression_keeps_the_best_draft(candidate, monkeypatch):  # noqa: F811
    worse = reviewer(lambda d: 40 if any(i["text"] == BETTER for i in d["items"]) else 75)
    result = run(monkeypatch, hr_review=worse, draft_revision=edit(BETTER))
    assert result["run"]["stopping_reason"] == "no_improvement"
    assert BETTER not in json.dumps(result["draft"])
    assert result["review"]["scores"]["hr"] == 75


@pytest.mark.usefixtures("base_review")
def test_fabricated_edit_is_rejected(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(lambda d: 70), draft_revision=edit(FAKE))
    assert "40 percent" not in json.dumps(result["draft"])
    assert result["run"]["history"][0]["rejected"]


@pytest.mark.usefixtures("base_review")
def test_timeout_during_revision_keeps_the_draft(candidate, monkeypatch):  # noqa: F811
    def down(data):
        raise TimeoutError("down")

    result = run(monkeypatch, hr_review=reviewer(lambda d: 70), draft_revision=down)
    assert result["run"]["stopping_reason"] == "model_unavailable"
    assert result["draft"]["status"] == "partial" and result["projects"]


@pytest.mark.usefixtures("base_review")
def test_genuine_gap_does_not_trigger_rewrites(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch)
    assert result["run"]["iterations"] == 0
    assert result["run"]["stopping_reason"] == "no_actionable_findings"
    assert any(f["category"] == "candidate_gap" for f in result["review"]["findings"])


@pytest.mark.usefixtures("base_review")
def test_targets_met_needs_no_extra_calls(candidate, monkeypatch):  # noqa: F811
    use(monkeypatch)
    result = ro.optimize_resume("Intern. Required: Python, FastAPI, PostgreSQL. Preferred: Docker. x")
    assert result["run"]["stopping_reason"] == "targets_met" and result["run"]["iterations"] == 0


@pytest.mark.usefixtures("base_review")
def test_conflicting_reviewers_still_stop(candidate, monkeypatch):  # noqa: F811
    result = run(monkeypatch, hr_review=reviewer(lambda d: 60),
                 technical_review=reviewer(lambda d: 100), draft_revision=edit(BETTER))
    assert result["run"]["stopping_reason"] == "no_improvement"


@pytest.mark.usefixtures("base_review")
def test_all_drafts_invalid_restores_saved_wording(candidate, monkeypatch):  # noqa: F811
    def reject(data):
        return {"claims": [{"item_id": "summary", "verdict": "unsupported",
                            "rationale": "not proven"}], "findings": []}

    result = run(monkeypatch, draft_audit=reject)
    assert result["summary"] == "Saved summary text written by the candidate."
    assert result["draft"]["status"] == "partial" and not ro._cache


# ======================================================================
# from test_critic_cycle.py
# ======================================================================
from backend.ai import resume_optimizer as ro


def _state(**changes):
    state = {
        "selected": [{"title": "Demo"}],
        "accepted": {},
        "revision_count": 1,
    }
    return {**state, **changes}


def test_incomplete_draft_is_retried():
    assert ro._route_after_critic(_state()) == "generate_content"


def test_cycle_stops_at_the_limit():
    assert ro._route_after_critic(_state(revision_count=ro.MAX_DRAFTS)) == "finalize"


def test_complete_draft_moves_on():
    done = {"Demo": ["a", "b", "c"]}
    assert ro._route_after_critic(_state(accepted=done)) == "finalize"


def test_no_projects_moves_on():
    assert ro._route_after_critic(_state(selected=[])) == "finalize"


# ======================================================================
# from test_final_deadline.py
# ======================================================================
import pytest

from backend.ai import budget, diagnostics


def test_call_reservations_are_counted_without_a_cumulative_limit(monkeypatch):
    monkeypatch.setenv("RESUME_MAX_MODEL_CALLS", "8")
    with diagnostics.run():
        for _ in range(12):
            budget.reserve("resume_drafting")
        assert diagnostics.calls_made() == 12
        assert budget.available(100_000)
        assert budget.exhausted() == ""


def test_timeout_is_not_clamped_to_a_cumulative_deadline():
    with diagnostics.run() as run:
        run["started_monotonic"] -= 10_000
        assert budget.call_timeout(120) == 120
        assert budget.remaining_seconds() == float("inf")
