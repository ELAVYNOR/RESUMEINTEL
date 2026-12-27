# ======================================================================
# from test_skill_selector.py
# ======================================================================
import json

from backend.resume.skill_selector import (
    MAX_PER_CATEGORY,
    MAX_SOFT,
    MAX_TOTAL,
    select_skills,
)


def load_pool():
    with open("data/personal/skills.json", encoding="utf-8") as file:
        data = json.load(file)
    return {
        category: [
            skill["name"]
            for skill in values["skills"]
            if skill.get("enabled")
        ]
        for category, values in data.items()
        if values.get("enabled", True)
    }


PROJECTS = json.load(
    open("data/projects/projects.json", encoding="utf-8")
)[:2]


def total(result):
    return sum(len(values) for values in result.values())


def test_backend_job_has_no_ai_and_no_injected_cloud():
    pool = load_pool()
    result = select_skills(
        pool,
        [],
        {
            "role": "Backend Developer",
            "skills": ["Python", "SQL", "REST API", "Git"],
        },
    )
    assert "ai_ml" not in result
    # Cloud skills come only from the user's pool — never injected defaults.
    cloud = result.get("cloud", [])
    assert set(cloud) <= set(pool.get("cloud", []))
    assert "Google Cloud Platform" not in cloud or (
        "Google Cloud Platform" in pool.get("cloud", [])
    )
    assert "Python" in result["languages"]


def test_project_technologies_are_selected_from_the_saved_pool():
    result = select_skills(
        {"tools": ["React", "ChromaDB", "SQLAlchemy"]},
        [{"technologies": ["React", "ChromaDB"]}],
        {"role": "Backend Developer"},
    )
    assert result["tools"] == ["React", "ChromaDB"]


def test_security_category_is_selected_for_a_soc_role():
    result = select_skills(
        {"security": ["Nmap", "Wireshark", "SIEM alert triage"]},
        [],
        {"role": "SOC analyst"},
    )
    assert result["security"] == ["Nmap", "Wireshark"]


def test_vague_programming_gets_languages_from_pool():
    result = select_skills(
        load_pool(),
        PROJECTS,
        {
            "role": "Trainee",
            "keywords": ["good programming skills", "communication skills"],
        },
    )
    assert 1 <= len(result["languages"]) <= 3
    assert set(result["languages"]) <= set(load_pool()["languages"])


def test_skill_limits_are_enforced():
    pool = load_pool()
    result = select_skills(
        pool,
        PROJECTS,
        {
            "role": "Full stack ML cloud engineer",
            "skills": [
                skill
                for category_skills in pool.values()
                for skill in category_skills
            ],
        },
    )
    assert total(result) <= MAX_TOTAL
    assert all(
        len(values) <= (
            MAX_SOFT if category == "soft_skills" else MAX_PER_CATEGORY
        )
        for category, values in result.items()
    )


# ======================================================================
# from test_skill_limits.py
# ======================================================================
"""Core skills survive the limits, and no lone Soft Skills line is printed."""
from backend.resume.skill_selector import MAX_TOTAL, fit_skills, limit_category


def total_skill_limits(skills):
    return sum(map(len, skills.values()))


FULL = {
    "languages": ["Python", "TypeScript", "Go", "SQL"],
    "ai_ml": ["Scikit-learn", "LangGraph", "RAG", "Machine Learning", "Generative AI",
              "Vector Embeddings", "TensorFlow", "Pandas", "NumPy"],
    "tools": ["FastAPI", "React", "Docker", "SQLAlchemy", "ChromaDB", "Linux",
              "REST API", "Git", "GitHub", "Postman"],
    "databases": ["PostgreSQL", "MySQL", "MongoDB"],
    "security": ["Nmap", "Wireshark", "SIEM alert triage"],
    "cs_fundamentals": ["Object-Oriented Programming", "Computer Networks", "DBMS",
                        "Data Structures and Algorithms"],
    "cloud": ["AWS", "Microsoft Azure", "Vercel", "Render"],
    "soft_skills": ["Problem Solving", "Communication", "Teamwork", "Critical Thinking"],
}


def test_a_full_profile_keeps_every_technical_basic():
    result = fit_skills(FULL)
    assert total_skill_limits(result) <= MAX_TOTAL
    for category in ("tools", "cs_fundamentals", "ai_ml"):
        assert result[category] == FULL[category]
    assert "soft_skills" not in result
    assert all(len(names) >= 2 for names in result.values())


def test_line_cap_keeps_core_skills_in_their_order():
    names = [f"tool{n}" for n in range(12)] + ["Git", "GitHub"]
    result = limit_category("tools", names)
    assert len(result) == 10 and result[-2:] == ["Git", "GitHub"]


def test_lone_soft_skill_is_not_printed():
    skills = {"languages": ["Python"], "soft_skills": ["Problem Solving"]}
    assert fit_skills(skills) == {"languages": ["Python"]}


def test_input_is_not_changed():
    fit_skills(FULL)
    assert total_skill_limits(FULL) == 41
