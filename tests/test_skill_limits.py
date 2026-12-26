"""Core skills survive the limits, and no lone Soft Skills line is printed."""
from backend.resume.skill_selector import MAX_TOTAL, fit_skills, limit_category


def total(skills):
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
    assert total(result) <= MAX_TOTAL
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
    assert total(FULL) == 41
