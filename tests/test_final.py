# ======================================================================
# from test_stage6_final.py
# ======================================================================
# tests/test_stage6_final.py
"""Stage 6: final artifact checks, confirmed skills, runs (model mocked, no browser)."""
import copy
import hashlib
import threading
import time
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from backend.ai import (analyzer, budget, compare, diagnostics, final_review, meta_client,
                        progress, resume_optimizer as ro, runs)
from backend.ai.skill_registry import registry
from backend.generator import html_generator, pdf_verify
from backend.resume import engine
from backend.generator.pdf_verify import normalize
from tests.fake_model import fake_analyze
from tests.test_matching import JOBS, candidate  # noqa: F401
from tests.test_writing import app_data  # noqa: F401


def test_every_skill_is_used_by_a_task():
    index = registry._index()
    skills = {k for k, v in index["documents"].items() if v["kind"] == "skill"}
    used = {d.id for task in index["tasks"] for d in registry.documents_for(task)}
    assert len(skills) == 25 and skills <= used


def test_fitting_removal_creates_a_new_draft_version(candidate):
    draft = ro.optimize_resume(JOBS["backend"])["draft"]
    everything = " ".join(
        [draft["summary"]] + [x for n in draft["skills"].values() for x in n]
        + [s for r in draft["projects"] for s in [r["title"], *r["highlights"]]])
    assert final_review.fitted_draft(draft, everything)["draft_id"] == draft["draft_id"]
    lost = draft["projects"][-1]["title"]
    fitted = final_review.fitted_draft(draft, everything.replace(lost, ""))
    assert fitted["draft_id"] != draft["draft_id"] and len(fitted["projects"]) == len(draft["projects"]) - 1


def test_fitting_keeps_only_skills_present_in_pdf_text():
    draft = {
        "draft_id": "draft-1", "parent_id": None, "claim_evidence": {},
        "headline": "", "summary": "", "skills": {"technical": ["Python", "SQL"]},
        "experience": [], "projects": [], "achievements": [],
    }

    fitted = final_review.fitted_draft(draft, "Python developer")

    assert fitted["skills"] == {"technical": ["Python"]}
    assert fitted["draft_id"] != draft["draft_id"]


def test_confirmed_skill_is_in_the_reviewed_draft(candidate):
    result = ro.optimize_resume(JOBS["cybersecurity"], confirmed=("SIEM",))
    assert any("SIEM" in names for names in result["draft"]["skills"].values())
    assert result["review"]["content_hash"]


def test_normalize_keeps_numbers_and_negation():
    assert normalize("not  40\n%") == "not40%"
    assert normalize("ﬁle") == "file"


def wait(run):
    for _ in range(200):
        if run.view()["terminal"]:
            return run.view()
        time.sleep(0.01)
    raise AssertionError("run did not finish")


def test_runs_are_private_ordered_and_idempotent():
    def job():
        progress.emit("a")
        return {"ai_status": "optimized"}

    run = runs.start("u1", "req-1", job)
    view = wait(run)
    assert [e["sequence"] for e in view["events"]] == [1, 2] and view["status"] == "optimized"
    assert runs.start("u1", "req-1", job) is run
    with pytest.raises(Exception):
        runs.get("u2", run.id)


def test_cancel_stops_the_work_and_keeps_the_state():
    reached = []

    def job():
        time.sleep(0.1)
        progress.check()
        reached.append(1)
        return {}

    run = runs.start("u3", "", job)
    runs.cancel("u3", run.id)
    time.sleep(0.2)
    assert run.view()["status"] == "canceled" and not reached


def test_cancel_waits_for_worker_to_observe_cancellation():
    started, release = threading.Event(), threading.Event()

    def job():
        started.set()
        release.wait(timeout=2)
        progress.check()
        return {"ai_status": "optimized"}

    run = runs.start("u4", "", job)
    assert started.wait(timeout=1)
    runs.cancel("u4", run.id)
    assert run.view()["status"] == "canceling"
    release.set()
    assert wait(run)["status"] == "canceled"


# ---------------------------------------------------------------- 1. skills
def skills_draft(names):
    return {"draft_id": "d1", "parent_id": None, "claim_evidence": {}, "headline": "",
            "summary": "", "skills": {"languages": names}, "experience": [],
            "projects": [], "achievements": []}


@pytest.mark.parametrize("names,printed,kept", [
    (["Python", "Java", "Go", "Rust", "Ruby"], "Python", ["Python"]),
    (["Python", "Java"], "nothing here", None),
    (["Java", "JavaScript"], "JavaScript", ["JavaScript"]),
    (["C", "C++", "C#"], "C++, C#", ["C++", "C#"]),
    (["SQL", "MySQL"], "MySQL", ["MySQL"]),
    (["Machine Learning", "Python", "python"], "Machine\nLearning, Python",
     ["Machine Learning", "Python"]),
])
def test_each_skill_is_checked_on_its_own(names, printed, kept):
    text = f"Name\nSummary\nKnows Go and Rust\nTechnical Skills\nLanguages: {printed}"
    fitted = final_review.fitted_draft(skills_draft(names), text,
                                       headings=["Summary", "Technical Skills"])
    assert fitted["skills"].get("languages") == kept


# ---------------------------------------------------------------- finalize harness
def pdf_text(html):
    soup = BeautifulSoup(Path(html).read_text(encoding="utf-8"), "html.parser")
    for hidden in soup.select("[hidden]"):
        del hidden["hidden"]
    return soup.select_one(".container").get_text("\n", strip=True)


class Harness:
    """Real templates; only the browser and the PDF parser are replaced."""

    def __init__(self, tmp_path, monkeypatch, app):
        def out_dir(name):
            (tmp_path / name).mkdir(exist_ok=True)
            return tmp_path / name

        monkeypatch.setattr(html_generator, "out_dir", out_dir)
        monkeypatch.setattr(final_review, "load_personal_data", engine.load_personal_data)
        monkeypatch.setattr(pdf_verify, "verify", self.verify)
        result = engine.generate_resume(JOBS["backend"])
        self.resume, self.context = result["resume"], result["context"]
        self.tmp, self.levels, self.fail, self.edit = tmp_path, [], lambda level: "", None

    def verify(self, pdf, measure, photo=False):
        data = Path(pdf).read_bytes()
        name, detail = "within_bounds", measure["fail"]
        return {"checks": [{"name": name, "status": "fail" if detail else "pass",
                            "evidence": detail}],
                "text": data.decode().split("\n", 1)[1], "page_count": 1,
                "page_size": (595, 842), "sha256": hashlib.sha256(data).hexdigest()}

    def render(self, resume, layout=0):
        self.levels.append(layout)
        html = html_generator.generate_html(resume)
        if self.edit:
            html.write_text(self.edit(html.read_text(encoding="utf-8")), encoding="utf-8")
        headings = [h.get_text(strip=True) for h in BeautifulSoup(
            html.read_text(encoding="utf-8"), "html.parser").find_all("h2")]
        variants = []
        for name in ("resume", "resume_photo"):
            pdf = self.tmp / f"{name}.pdf"
            pdf.write_text(f"{name} {layout}\n{pdf_text(html)}", encoding="utf-8")
            variants.append({"name": name, "html": html, "pdf": pdf, "photo": False,
                             "removed": [], "measure": {
                                 "headings": headings, "min_font_pt": 9,
                                 "fail": self.fail(layout)}})
        return variants

    def run(self):
        with diagnostics.run():
            return final_review.finalize(self.render, self.resume, self.context)


@pytest.fixture
def harness(app_data, tmp_path, monkeypatch):  # noqa: F811
    return Harness(tmp_path, monkeypatch, app_data)


def use_model(monkeypatch, calls=None, **override):
    monkeypatch.setattr(analyzer, "analyze", fake_analyze(calls, override=override))


# ---------------------------------------------------------------- 2, 4, 9
def test_identical_content_in_two_files_is_reviewed_per_artifact(harness, monkeypatch):
    calls = []
    use_model(monkeypatch, calls)
    _, outcome = harness.run()
    a, b = outcome["variants"]
    assert a["artifact_id"] != b["artifact_id"] and len(a["artifact_id"]) == 64
    assert a["content_hash"] == b["content_hash"]
    assert calls.count("final_review") == 2 and calls.count("layout_review") == 2
    assert calls.count("hr_review") == 1
    assert not a["differences"] and not b["differences"]
    final = outcome["scores"]["final"]
    assert [s["variant"] for s in final] == ["resume", "resume_photo"]
    assert final[0]["artifact_id"] == a["artifact_id"] and final[0]["available"]
    assert outcome["scores"]["selected"]["available"]
    assert outcome["status"] == "limited"              # no visual review ran
    assert outcome["checks"]["visual_review"] == "unavailable"


def test_stale_identifiers_and_unavailable_reviewers(harness, monkeypatch):
    def stale(data):
        return {"artifact_id": "old", "draft_version": "old", "content_hash": "old",
                "status": "ready", "differences": [], "findings": [], "candidate_gaps": [],
                "unavailable_checks": [], "summary": ""}

    def down(data):
        raise RuntimeError("offline")

    use_model(monkeypatch, final_review=stale, hr_review=down,
              layout_review=lambda data: {"not": "the schema"})
    _, outcome = harness.run()
    entry = outcome["variants"][0]
    assert entry["final_review"] is None and entry["layout_review"] is None
    assert entry["score_set"]["scores"]["hr"] == {"score": None, "available": False}
    assert outcome["status"] == "limited"


@pytest.mark.parametrize("checks,actionable,status", [
    ({"deterministic": "pass", "visual_review": "pass"}, False, "verified"),
    ({"deterministic": "pass", "visual_review": "unavailable"}, False, "limited"),
    ({"deterministic": "pass", "visual_review": "not_applicable"}, False, "verified"),
    ({"deterministic": "pass"}, True, "needs_revision"),
    ({"deterministic": "fail"}, False, "failed"),
    ({"evidence": "fail"}, True, "failed"),
])
def test_status_aggregation(checks, actionable, status):
    assert final_review.aggregate(checks, actionable) == status


# ---------------------------------------------------------------- 3. sections
def reasons(harness, edit=None, change=None):
    harness.edit = edit
    draft = harness.context["draft"]
    resume = harness.resume.model_copy(deep=True)
    if change:
        change(resume)
    html = harness.render(resume)[0]["html"]
    soup = BeautifulSoup(html.read_text(encoding="utf-8"), "html.parser")
    report = compare.reconcile(
        draft, harness.resume, final_review._profile_header(), str(soup), pdf_text(html),
        [h.get_text(strip=True) for h in soup.find_all("h2")], [])
    return {(r["section"], r["reason"]) for r in compare.defects(report)}


def test_every_section_is_compared(harness):
    assert not reasons(harness)
    assert ("education", "missing") in reasons(harness, change=lambda r: r.education.clear())
    changed = reasons(harness, change=lambda r: r.header.update(professional_title="Lead"))
    assert ("header", "missing") in changed
    bullet = harness.context["draft"]["projects"][0]["highlights"][0]
    assert any(s == "projects" for s, _ in reasons(
        harness, edit=lambda h: h.replace(bullet, "")))
    added = reasons(harness, edit=lambda h: h.replace(
        "</ul>", "<li>Led 40 engineers</li></ul>", 1))
    assert ("projects", "unsupported_addition") in added
    twice = reasons(harness, edit=lambda h: h.replace(
        "</ul>", f"<li>{bullet}</li></ul>", 1))
    assert ("all", "duplicate_claim") in twice


def test_certification_and_skill_omissions_are_reported(harness):
    draft = harness.context["draft"]
    if draft["certifications"]:
        assert ("certifications", "missing") in reasons(
            harness, change=lambda r: r.certifications.clear())
    first = next(iter(draft["skills"].values()))[0]
    assert ("skills", "missing") in reasons(
        harness, change=lambda r: next(iter(r.skills.values())).remove(first))


# ---------------------------------------------------------------- 5. title
def test_titles_are_revalidated(harness):
    from backend.ai.snapshot import build_snapshot
    snapshot = build_snapshot("fresher")
    check = lambda title: engine.check_title(title, "explicit", snapshot,
                                             {"skills": ["Kubernetes"]})
    assert check("Aspiring Backend Developer")["status"] == "ok"
    assert check("Backend Developer")["status"] == "target_role"
    senior = check("Senior Backend Developer")
    assert senior["status"] == "unsupported" and senior["alternative"] == "Aspiring Backend Developer"
    assert check("Kubernetes Engineer")["status"] == "unsupported"
    with pytest.raises(ValueError):
        engine.generate_resume(JOBS["backend"], target_title="Principal Engineer")
    explicit = engine.generate_resume(JOBS["backend"], target_title="Backend Developer")
    assert explicit["resume"].header["professional_title"] == "Backend Developer"
    assert explicit["context"]["draft"]["headline"] == "Backend Developer"


# ---------------------------------------------------------------- 6, 7
def test_layout_failure_is_corrected_by_a_rerender(harness):
    harness.fail = lambda level: "" if level else "a line leaves the page"
    _, outcome = harness.run()
    assert harness.levels == [0, 1] and outcome["correction"] == "applied"
    assert outcome["checks"]["deterministic"] == "pass"


def test_exhausted_layout_retries_stay_failed_and_keep_files(harness):
    harness.fail = lambda level: "still outside"
    variants, outcome = harness.run()
    assert harness.levels == [0, 1, 2] and outcome["status"] == "failed"
    assert outcome["correction"] == "rejected"
    assert variants[0]["pdf"].read_text().startswith("resume 0")


def finding(data):
    item = next(i for i in data["approved"] if ".bullet." in i["item_id"])
    return {**{k: data[k] for k in ("artifact_id", "draft_version", "content_hash")},
            "status": "revise", "differences": [], "candidate_gaps": [],
            "unavailable_checks": [], "summary": "", "findings": [{
                "severity": "major", "item_id": item["item_id"],
                "evidence_ids": item["evidence_ids"], "correction": "Tighten it."}]}


def test_render_failure_rolls_back(harness, monkeypatch):
    use_model(monkeypatch, final_review=finding)
    draft = harness.context["draft"]
    better = {**copy.deepcopy(draft), "draft_id": "new", "summary": "Different"}
    monkeypatch.setattr(final_review, "_correct", lambda context, findings: better)
    first = harness.render

    def render(resume, layout=0):
        variants = first(resume, layout)
        if resume.summary["content"] == "Different":
            variants[0]["pdf"].write_text("broken")
            raise RuntimeError("browser crashed")
        return variants

    harness.render = render
    variants, outcome = harness.run()
    assert outcome["correction"] == "rejected"
    assert "render failed" in outcome["correction_log"][0]["reason"]
    assert variants[0]["pdf"].read_text().startswith("resume 0")
    assert harness.context["draft"]["draft_id"] == draft["draft_id"]
    assert harness.resume.summary["content"] != "Different"


def test_quality_regression_and_missing_reports_are_rejected(harness):
    _, old = harness.run()
    draft = harness.context["draft"]
    old["corrections"] = [{"item_id": "x"}]

    def candidate(scores):
        new = copy.deepcopy(old)
        new["corrections"] = []
        for entry in new["variants"]:
            entry["content_hash"] = "changed"
            entry["recheck"]["scores"].update(scores)
        return final_review.regression(old, new, draft, draft)

    assert candidate({}) == ""
    assert candidate({"hr": 94.0}) == ""               # inside the tolerance
    assert "score fell" in candidate({"hr": 70.0})
    assert "unavailable" in candidate({"ats": None})


def test_accepted_draft_controls_project_order_and_removal(harness):
    draft = copy.deepcopy(harness.context["draft"])
    draft["projects"] = list(reversed(draft["projects"]))[:-1]
    new = final_review.apply_draft(harness.resume, draft, harness.context)
    assert [p["id"] for p in new.projects] == [p["id"] for p in draft["projects"]]


# ---------------------------------------------------------------- 8. vision
def test_vision_follows_the_configured_model(monkeypatch):
    model = {"name": "gemini-2.5-flash"}
    monkeypatch.delenv("LLM_VISION", raising=False)
    monkeypatch.setattr(analyzer, "provider_status",
                        lambda: {"gemini": {"model": model["name"]}})
    assert analyzer.supports_vision("gemini")
    model["name"] = "text-only-model"
    assert not analyzer.supports_vision("gemini")
    monkeypatch.setenv("LLM_VISION", "on")
    assert analyzer.supports_vision("gemini")


def test_meta_payload_carries_the_image_only_when_given():
    settings = {"model": "m", "reasoning": "", "json_mode": False}
    plain = meta_client._build_payload(settings, "p", 10, True, set(), "max_tokens")
    assert plain["messages"][0]["content"] == "p"
    seen = meta_client._build_payload(settings, "p", 10, True, set(), "max_tokens", b"png")
    assert seen["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/png")


def test_supported_model_receives_the_page_image(harness, monkeypatch):
    images = []
    inner = fake_analyze()

    def analyze(prompt, json_mode=False, max_output_tokens=1200, image=None):
        images.append(image)
        return inner(prompt).replace('"unavailable_checks": ["visual"]',
                                     '"unavailable_checks": []')

    monkeypatch.setattr(analyzer, "analyze", analyze)
    monkeypatch.setattr(final_review, "supports_vision", lambda: True)
    monkeypatch.setattr(final_review.page_image, "masked_page_png", lambda *a: b"png")
    _, outcome = harness.run()
    assert images.count(b"png") == 2
    assert outcome["checks"]["visual_review"] == "pass" and outcome["status"] == "verified"


# ---------------------------------------------------------------- 10. runs
def test_queued_cancel_duplicate_and_concurrent_start():
    queued = runs.Run("q", "r")
    queued.request_cancel()
    assert not queued.begin()
    queued.finish("optimized", result={"late": True})
    assert queued.view()["status"] == "canceled" and queued.view()["result"] is None
    queued.add("late")
    assert not queued.view()["events"]

    release = threading.Event()
    first = runs.start("u5", "same", lambda: release.wait(2) and {})
    assert runs.start("u5", "same", dict) is first
    with pytest.raises(Exception):
        runs.start("u5", "other", dict)
    with pytest.raises(Exception):
        runs.cancel("intruder", first.id)
    release.set()
    wait(first)


def test_a_failing_job_frees_the_slot():
    def boom():
        raise RuntimeError("x")

    assert wait(runs.start("u6", "", boom))["status"] == "failed"
    assert wait(runs.start("u6", "", dict))["status"] == "optimized"


# ---------------------------------------------------------------- 11. budget
def test_model_calls_ignore_cumulative_deadline():
    with diagnostics.run() as run:
        run["started_monotonic"] -= 10_000
        budget.reserve("hr_review")
        budget.reserve("resume_drafting")
        assert diagnostics.calls_made() == 2
        assert budget.call_timeout(120) == 120


def test_parallel_reservations_count_without_a_cumulative_limit(monkeypatch):
    monkeypatch.setenv("RESUME_MAX_MODEL_CALLS", "8")
    taken = []

    def take():
        budget.reserve("hr_review")
        taken.append(1)

    with diagnostics.run():
        threads = [threading.Thread(target=analyzer.with_context(take)) for _ in range(30)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(taken) == 30 and diagnostics.calls_made() == 30
        assert budget.exhausted() == ""


def test_token_usage_is_recorded_without_a_cumulative_limit(monkeypatch):
    monkeypatch.setenv("RESUME_MAX_TOKENS", "100")
    with diagnostics.run():
        diagnostics.attempt()
        diagnostics.attempt()
        assert diagnostics.calls_made() == 2
        diagnostics.usage("meta", 90, 20)
        assert budget.exhausted() == ""


def test_exhausted_budget_gives_limited_not_verified(harness, monkeypatch):
    calls = []
    use_model(monkeypatch, calls)
    monkeypatch.setattr(final_review, "_budget", lambda n: False)
    _, outcome = harness.run()
    assert not calls and outcome["status"] == "limited"
    assert outcome["variants"][0]["final_scores"] == {}


def test_accepted_content_correction_is_committed(harness, monkeypatch):
    better = copy.deepcopy(harness.context["draft"])
    better["draft_id"] = "better"
    better["summary"] = harness.context["draft"]["summary"].replace("clear", "readable")

    def review(data):
        if "readable programs" in data["extracted_text"]:
            return {**finding(data), "status": "ready", "findings": []}
        return finding(data)

    use_model(monkeypatch, final_review=review)
    monkeypatch.setattr(final_review, "_correct", lambda context, findings: better)
    _, outcome = harness.run()
    assert outcome["correction"] == "applied"
    assert harness.context["draft"]["draft_id"] == "better"
    assert "readable" in harness.resume.summary["content"]


def test_page_overflow_uses_a_tighter_layout_before_failing(harness):
    inner = harness.render

    def render(resume, layout=0):
        if not layout:
            raise ValueError("Resume is still more than 1 page.")
        return inner(resume, layout)

    harness.render = render
    _, outcome = harness.run()
    assert outcome["correction"] == "applied" and harness.levels == [1]


# ======================================================================
# from test_step1_last_edges.py
# ======================================================================
from backend.qito.resume_context import optimize_prompt
from backend.qito.semantic_context import shortlist


def test_repair_preserves_instruction_text():
    prompt = ('## TRUSTED INSTRUCTIONS\nTask: draft_revision (version 1)\n'
              'Put concise evidence-linked rationales in the fields that exist for them.\n'
              '\n## REJECTED ANSWER\nunchanged')
    assert optimize_prompt(prompt).prompt == prompt


def test_empty_neighbours_require_full_context():
    data = {'requirements': [{'id': 'r', 'term': 'Python'}],
            'evidence': [{'id': 'a', 'type': 'project', 'text': 'Python'},
                         {'id': 'b', 'type': 'project', 'text': 'Other'}],
            'retrieval_hints': {'r': ['a']}}
    assert shortlist(data, {}, lambda texts: set()) is None


def test_wrong_section_and_malformed_items():
    from backend.ai.resume_writer import merge_answers

    wanted = {'headline': False, 'summary': False, 'bullets': {'p': 1}, 'achievements': []}
    line = {'text': 'Built it', 'evidence_ids': ['e']}
    answer = {'experience': [{'id': 'p', 'bullets': [line]}],
              'projects': [None, {'id': 'p', 'bullets': [None, line]}]}
    assert merge_answers([(wanted, answer)], {'projects': ['p'], 'experience': []}) == {
        'projects': [{'id': 'p', 'bullets': [line]}]}
