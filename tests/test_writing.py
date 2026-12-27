# ======================================================================
# from test_stage3_writing.py
# ======================================================================
# tests/test_stage3_writing.py
"""Stage 3 exit gate: strategy, grounded writing and assembly."""
import json
import re

import pytest

from backend.ai import analyzer, resume_optimizer as ro
from backend.resume import engine
from backend.generator.html_generator import env
from tests.fake_model import fake_analyze
from tests.test_matching import JOBS, candidate  # noqa: F401

JOB_ENTRY = {"company": "Example Labs", "position": "Intern", "start_date": "2025-05",
             "end_date": "2025-07", "responsibilities": [
                 "Wrote FastAPI endpoints that return stored records to the web page.",
                 "Added PostgreSQL queries that filter records by their recorded status."]}


@pytest.fixture
def app_data(candidate, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "load_personal_data", lambda: {
        k: json.loads(json.dumps(v)) for k, v in candidate.items() if not k.startswith("_")})
    return candidate


def use(monkeypatch, **override):
    monkeypatch.setattr(analyzer, "analyze", fake_analyze(override=override))
    ro._cache.clear()


def test_three_roles_give_three_drafts(app_data):
    drafts = [engine.generate_resume(job)["resume"] for job in JOBS.values()]
    assert len({r.header["professional_title"] for r in drafts}) == 3
    assert len({r.summary["content"] for r in drafts}) == 3
    assert len({json.dumps(r.skills) for r in drafts}) == 3
    assert len({r.projects[0]["title"] for r in drafts}) == 3


def test_experience_is_tailored_and_facts_are_unchanged(app_data, monkeypatch):
    app_data["experience"] = [JOB_ENTRY]

    def rewrite(data):
        from tests.fake_model import ANSWERS
        answer = ANSWERS["resume_drafting"](data)
        for job in answer["experience"]:
            job["bullets"][0]["text"] = "Created FastAPI endpoints serving stored records to the web page"
        return answer

    use(monkeypatch, resume_drafting=rewrite)
    result = engine.generate_resume(JOBS["backend"], profile_type="experienced")
    job = result["resume"].experience[0]
    assert job["highlights"][0].startswith("Created FastAPI endpoints")
    for key in ("company", "position", "start_date", "end_date", "responsibilities"):
        assert job[key] == JOB_ENTRY[key]
    assert result["validation"]["experience_unchanged"]


def test_invented_claims_are_rejected_and_labelled(app_data, monkeypatch):
    def invent(data):
        cited = [data["background"][0]["id"]]
        return {
            "headline": {"text": "Senior Security Engineer", "evidence_ids": cited},
            "summary": {"text": "Expert with 9 years of SIEM. Led 40 people.",
                        "evidence_ids": cited},
            "projects": [{"id": p["id"], "bullets": [{
                "text": "Cut alert noise by 90 percent using a custom SIEM pipeline for teams",
                "evidence_ids": [p["evidence"][0]["id"]]}]} for p in data["projects"]],
        }

    use(monkeypatch, resume_drafting=invent)
    result = engine.generate_resume(JOBS["cybersecurity"])
    resume = result["resume"]
    text = json.dumps([resume.summary, resume.projects, resume.header])
    assert not any(w in text for w in ("SIEM", "Senior", "90", "40 people"))
    assert ro.optimize_resume(JOBS["cybersecurity"])["draft"]["status"] == "partial"
    assert not ro._cache        # a fallback result is never cached as AI output


def test_preferences_and_budgets_are_respected(app_data):
    app_data["preferences"] = {"layout": {"max_projects": 1, "bullets_per_project": 1}}
    resume = engine.generate_resume(JOBS["backend"])["resume"]
    assert len(resume.projects) == 1 and len(resume.projects[0]["highlights"]) == 1


def test_saved_title_and_target_title_win(app_data):
    app_data["profile"]["professional_title"] = "Security Researcher"
    assert engine.generate_resume(JOBS["backend"])["resume"].header[
        "professional_title"] == "Security Researcher"
    assert engine.generate_resume(JOBS["backend"], target_title="Cloud Intern")[
        "resume"].header["professional_title"] == "Cloud Intern"


def test_confirmed_skills_only_from_the_missing_list(app_data):
    result = engine.generate_resume(JOBS["cybersecurity"], confirmed_skills=["SIEM"])
    assert "SIEM" in json.dumps(result["resume"].skills)
    with pytest.raises(ValueError):
        engine.generate_resume(JOBS["cybersecurity"], confirmed_skills=["Kubernetes"])


def test_builder_keeps_the_reviewed_draft(app_data):
    app_data["experience"] = [JOB_ENTRY]
    draft = ro.optimize_resume(JOBS["backend"])["draft"]
    resume = engine.generate_resume(JOBS["backend"])["resume"]
    assert resume.summary["content"] == draft["summary"]
    assert resume.experience == draft["experience"]
    assert resume.skills == draft["skills"]
    assert [p["highlights"] for p in resume.projects] == [p["highlights"] for p in draft["projects"]]


@pytest.mark.parametrize("sparse", [False, True])
def test_both_templates_render(app_data, sparse):
    if sparse:
        for key in ("projects", "education"):
            app_data[key] = []
        app_data["skills"] = {}
    else:
        app_data["experience"] = [JOB_ENTRY]
    resume = engine.generate_resume(JOBS["backend"])["resume"]
    for name in ("ats_one_page.html", "ats_one_page_photo.html"):
        html = env.get_template(name).render(
            profile_type="fresher", header=resume.header, summary=resume.summary,
            skills=resume.skills, projects=resume.projects, education=resume.education,
            experience=resume.experience, certifications=resume.certifications,
            achievements=resume.achievements)
        assert "Test" in html and "evidence_ids" not in html
        assert not re.search(r"(project|experience|skill)-[0-9a-f]{10}", html)


# ======================================================================
# from test_resume_profiles.py
# ======================================================================
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader


TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates" / "html"
TEMPLATES = ("ats_one_page.html", "ats_one_page_photo.html")


@pytest.mark.parametrize("template_name", TEMPLATES)
def test_resume_templates_use_profile_specific_sections(template_name):
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR))
    env.filters["month_year"] = lambda value: value
    template = env.get_template(template_name)
    context = {
        "header": {},
        "summary": {"content": "Objective"},
        "skills": {"languages": ["Python"]},
        "projects": [{"title": "Project"}],
        "education": [{"degree": "Degree", "college": "College"}],
        "experience": [{"position": "Intern", "company": "Company"}],
        "certifications": [{"title": "Certificate"}],
        "achievements": [{"title": "Award", "description": "Description"}],
    }

    fresher = template.render(profile_type="fresher", **context)
    fresher_headings = (
        "Summary",
        "Education",
        "Technical Skills",
        "Internships",
        "Projects",
        "Certifications",
        "Extracurriculars &amp; Awards",
    )
    positions = [fresher.index(f"<h2>{heading}</h2>") for heading in fresher_headings]
    assert positions == sorted(positions)

    experienced = template.render(profile_type="experienced", **context)
    experienced_headings = (
        "Summary",
        "Work Experience",
        "Technical Skills",
        "Projects",
        "Education",
        "Certifications",
    )
    positions = [
        experienced.index(f"<h2>{heading}</h2>")
        for heading in experienced_headings
    ]
    assert positions == sorted(positions)
    assert "Internships" not in experienced
    assert "Extracurriculars &amp; Awards" not in experienced
