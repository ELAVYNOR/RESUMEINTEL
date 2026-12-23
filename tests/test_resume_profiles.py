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
        "Career Objective",
        "Education",
        "Internships",
        "Projects",
        "Technical Skills",
        "Certifications",
        "Extracurriculars &amp; Awards",
    )
    positions = [fresher.index(f"<h2>{heading}</h2>") for heading in fresher_headings]
    assert positions == sorted(positions)

    experienced = template.render(profile_type="experienced", **context)
    experienced_headings = (
        "Professional Summary",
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
