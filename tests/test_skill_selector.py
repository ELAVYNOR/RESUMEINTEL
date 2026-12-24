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
