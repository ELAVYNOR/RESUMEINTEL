# tests/test_stage4_reviews.py
"""Stage 4 exit gate: evidence audit and independent reviews (model mocked)."""
import json

import pytest

from backend.ai import ats_score, resume_optimizer as ro, reviewers
from backend.ai.analyzer import analyze_job, to_legacy_analysis
from backend.ai.matcher import semantic_match
from backend.ai.snapshot import build_snapshot
from tests.fake_model import ANSWERS, data_of, fake_analyze, task_of
from tests.test_stage2_matching import JOBS, candidate  # noqa: F401
from tests.test_stage3_writing import use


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
