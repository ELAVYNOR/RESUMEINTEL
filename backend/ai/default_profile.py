"""Build the input for the default, general-purpose resume."""

from backend.data.personal_loader import load_personal_data
from backend.resume.engine import SKILL_CATEGORIES, get_enabled_skill_categories


DEFAULT_TITLE_FALLBACK = "Software Engineer"

CATEGORY_LABELS = {
    "languages": "Programming languages",
    "ai_ml": "AI and machine learning",
    "databases": "Databases",
    "security": "Security",
    "cs_fundamentals": "Computer science fundamentals",
    "tools": "Tools and frameworks",
    "cloud": "Cloud platforms",
    "soft_skills": "Soft skills",
}


def build_default_job_description(profile_type: str = "fresher") -> tuple[str, str]:
    """Return (job_description, professional_title) for the default resume."""
    personal = load_personal_data()
    pool = get_enabled_skill_categories(personal.get("skills", {}))

    lines = []
    for category in SKILL_CATEGORIES:
        skills = pool.get(category, [])
        if skills:
            lines.append(f"- {CATEGORY_LABELS[category]}: {', '.join(skills)}")

    if not lines:
        raise ValueError(
            "Add and enable your technical skills first, then generate the default resume."
        )

    profile = personal.get("profile", {})
    title = str(profile.get("professional_title") or "").strip() or DEFAULT_TITLE_FALLBACK
    level = "experienced" if profile_type == "experienced" else "entry-level"
    job_description = (
        f"General-purpose {level} {title} role.\n\n"
        "Responsibilities:\n"
        "- Apply the listed skills to deliver reliable work in this role\n"
        "- Solve problems, document the work and collaborate with a team\n"
        "- Learn new tools quickly and deliver results\n\n"
        "Requirements:\n" + "\n".join(lines) + "\n"
    )
    return job_description, title
