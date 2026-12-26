# backend/resume/engine.py
import uuid

from backend.ai import diagnostics
from backend.ai.keyword_guard import has_word, job_terms
from backend.ai.resume_optimizer import optimize_resume
from backend.data.personal_loader import load_personal_data
from backend.resume.builder import build_resume
from backend.resume.skill_selector import add_confirmed, select_skills
from backend.resume.recruiter_check import recruiter_check
from backend.resume.tailor import _JOB_NOUNS, _SENIORITY, headline_problem
from backend.resume.validator import validate_resume
from backend.ai.snapshot import build_snapshot, restore_certifications


SKILL_CATEGORIES = (
    "languages",
    "ai_ml",
    "security",
    "databases",
    "cs_fundamentals",
    "tools",
    "cloud",
    "soft_skills",
)


SKILL_ALIASES = {
    "rest apis": "rest api",
    "rest api development": "rest api",
    "restful api": "rest api",
    "restful apis": "rest api",
    "scikit learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "js": "javascript",
    "ts": "typescript",
    "postgres": "postgresql",
    "azure": "microsoft azure",
    "gcp": "google cloud platform",
    "object oriented programming": "object-oriented programming",
    "oops": "object-oriented programming",
    "database management systems": "dbms",
    "computer network": "computer networks",
}


PROJECT_SKILL_CATEGORIES = {
    "python": "languages",
    "java": "languages",
    "javascript": "languages",
    "typescript": "languages",
    "c": "languages",
    "c++": "languages",
    "sql": "languages",
    "machine learning": "ai_ml",
    "deep learning": "ai_ml",
    "tensorflow": "ai_ml",
    "pytorch": "ai_ml",
    "scikit-learn": "ai_ml",
    "shap": "ai_ml",
    "vision ai": "ai_ml",
    "gemini ai": "ai_ml",
    "gemini api": "ai_ml",
    "ollama": "ai_ml",
    "langgraph": "ai_ml",
    "rag": "ai_ml",
    "vector embeddings": "ai_ml",
    "postgresql": "databases",
    "mysql": "databases",
    "mongodb": "databases",
    "sqlite": "databases",
    "git": "tools",
    "github": "tools",
    "docker": "tools",
    "fastapi": "tools",
    "flask": "tools",
    "django": "tools",
    "rest api": "tools",
    "linux": "tools",
    "ffmpeg": "tools",
    "whisper": "tools",
    "faster-whisper": "tools",
    "opencv": "tools",
    "yt-dlp": "tools",
    "razorpay": "tools",
    "aws": "cloud",
    "microsoft azure": "cloud",
    "google cloud platform": "cloud",
    "vertex ai": "cloud",
    "cloud run": "cloud",
    "vercel": "cloud",
    "render": "cloud",
    "kubernetes": "tools",
}


# Related skills are evidence to highlight, not proof of proficiency
# in the missing skill itself.
RELATED_SKILLS = {
    "kubernetes": [
        "Docker",
        "Linux",
        "AWS",
        "Microsoft Azure",
        "Google Cloud Platform",
    ],
    "docker": [
        "Linux",
        "Kubernetes",
        "AWS",
        "Microsoft Azure",
        "Google Cloud Platform",
    ],
    "machine learning": [
        "Python",
        "TensorFlow",
        "PyTorch",
        "Scikit-learn",
    ],
    "deep learning": [
        "Machine Learning",
        "TensorFlow",
        "PyTorch",
    ],
    "cloud computing": [
        "AWS",
        "Microsoft Azure",
        "Google Cloud Platform",
    ],
    "rest api": [
        "FastAPI",
        "Flask",
        "Django",
    ],
    "sql": [
        "PostgreSQL",
        "MySQL",
        "SQLite",
    ],
}


def normalize_skill(value):
    """Normalize capitalization, whitespace, and common skill aliases."""
    if not isinstance(value, str):
        return ""

    key = " ".join(value.strip().casefold().split())
    return SKILL_ALIASES.get(key, key)


def unique_skills(skills):
    """Remove duplicate skills while preserving their original spelling."""
    result = []
    seen = set()

    for skill in skills:
        if not isinstance(skill, str) or not skill.strip():
            continue

        key = normalize_skill(skill)

        if key and key not in seen:
            result.append(skill.strip())
            seen.add(key)

    return result


def is_skill_relevant(skill: str, job_requirements: dict) -> bool:
    """Check whether a skill is explicitly or contextually relevant to a job."""
    skill_key = normalize_skill(skill)

    if not skill_key:
        return False

    job_text_parts = []

    for field in (
        "skills",
        "inferred_skills",
        "keywords",
        "responsibilities",
    ):
        values = job_requirements.get(field, [])

        if isinstance(values, list):
            job_text_parts.extend(
                value.casefold()
                for value in values
                if isinstance(value, str)
            )

    job_text = " ".join(job_text_parts)
    job_terms = {
        normalize_skill(value)
        for field in ("skills", "inferred_skills", "keywords")
        for value in job_requirements.get(field, [])
        if isinstance(value, str)
    }

    # Exact job-skill matches are the strongest relevance signal.
    if skill_key in job_terms:
        return True

    # Contextual rules prevent unrelated technologies from being included.
    context_rules = {
        "fastapi": (
            "backend development",
            "backend developer",
            "rest api",
            "restful api",
            "web services",
            "api development",
        ),
        "docker": (
            "docker",
            "containerization",
            "containerization",
            "devops",
            "deployment",
            "container orchestration",
        ),
        "git": (
            "git",
            "version control",
            "source control",
        ),
        "shap": (
            "shap",
            "explainable ai",
            "model interpretability",
            "model explainability",
            "interpretable machine learning",
        ),
    }

    allowed_contexts = context_rules.get(skill_key, ())

    return any(
        context in job_text
        for context in allowed_contexts
    )


def get_enabled_skill_categories(personal_skills: dict) -> dict:
    """Return only enabled categories and enabled skills."""
    enabled_categories = {}

    for category in SKILL_CATEGORIES:
        category_data = personal_skills.get(category, [])

        # Support the old list format for backward compatibility.
        if isinstance(category_data, list):
            enabled_categories[category] = unique_skills(category_data)
            continue

        if not isinstance(category_data, dict):
            continue

        if category_data.get("enabled", True) is not True:
            continue

        skills = category_data.get("skills", [])

        if not isinstance(skills, list):
            continue

        enabled_skills = []

        for skill in skills:
            if isinstance(skill, str):
                enabled_skills.append(skill)
                continue

            if not isinstance(skill, dict):
                continue

            if skill.get("enabled", True) is not True:
                continue

            name = skill.get("name")

            if isinstance(name, str) and name.strip():
                enabled_skills.append(name.strip())

        enabled_categories[category] = unique_skills(enabled_skills)

    return enabled_categories


def build_resume_skills(
    personal_skills: dict,
    projects: list,
    matching_skills: list,
    additional_resume_skills: list,
    matching_cs_fundamentals: list,
    confirmed_skills: list[str] | None = None,
    job_requirements: dict | None = None,
) -> dict:
    """Build Technical Skills for this job only from the enabled pool."""
    pool = get_enabled_skill_categories(personal_skills)
    matched = (
        list(matching_skills or [])
        + list(additional_resume_skills or [])
        + list(matching_cs_fundamentals or [])
    )
    return select_skills(
        pool=pool,
        projects=projects,
        job=job_requirements or {},
        matched=matched,
        confirmed=confirmed_skills or [],
    )


def build_skill_gap_recommendations(
    missing_skills: list,
    resume_skills: dict,
    projects: list,
) -> list:
    """Suggest relevant next steps for job skills not currently matched."""

    available = {
        normalize_skill(skill): skill
        for skills in resume_skills.values()
        if isinstance(skills, list)
        for skill in skills
        if isinstance(skill, str)
    }

    # Project technologies can provide additional context.
    project_technologies = set()

    for project in projects:
        if not isinstance(project, dict):
            continue

        technologies = project.get("technologies", [])

        if isinstance(technologies, list):
            project_technologies.update(
                normalize_skill(technology)
                for technology in technologies
                if isinstance(technology, str)
            )

    recommendations = []
    seen = set()

    for missing in missing_skills:
        if not isinstance(missing, str) or not missing.strip():
            continue

        key = normalize_skill(missing)

        if not key or key in seen:
            continue

        seen.add(key)

        related = RELATED_SKILLS.get(key, [])

        evidence = [
            skill
            for skill in related
            if normalize_skill(skill) in available
            or normalize_skill(skill) in project_technologies
        ]

        if evidence:
            action = (
                "Highlight the related skills and relevant project evidence. "
                "Do not claim proficiency in the missing skill without evidence."
            )
        else:
            action = (
                "Consider learning this skill and completing a practical "
                "project before listing it as a demonstrated skill."
            )

        recommendations.append(
            {
                "skill": missing.strip(),
                "status": "missing",
                "related_skills": evidence,
                "recommendation": action,
            }
        )

    return recommendations


def check_title(title: str, source: str, snapshot, analysis: dict) -> dict:
    """Revalidate the title that will really be printed. Nothing is overwritten here.

    status: ok | target_role (a role being applied for, not a held position) | unsupported.
    """
    title = " ".join(str(title or "").split())
    result = {"title": title, "source": source, "status": "ok", "reason": "", "alternative": ""}
    if not title:
        return result
    problem = headline_problem(title, snapshot, analysis)
    if not problem:
        return result
    evidence = " ".join(e.text + " " + " ".join(e.technologies)
                        for e in snapshot.contract.evidence)
    unsupported = [t for t in job_terms(analysis, ("skills", "inferred_skills"))
                   if has_word(title.casefold(), t) and not has_word(evidence, t)]
    if problem.startswith("headline names a position"):
        if not unsupported:
            result.update(status="target_role",
                          reason="Shown as the role applied for, not as a position held.")
            return result
        problem = f"title names unsupported skills: {unsupported}"
    nouns = [n for n in _JOB_NOUNS if has_word(title.casefold(), n)]
    drop = {w.casefold() for w in _SENIORITY} | {t.casefold() for t in unsupported}
    words = [w for w in title.split() if w.casefold() not in drop]
    alternative = " ".join(words) if nouns and words else ""
    result.update(status="unsupported", reason=problem.replace("headline", "title"),
                  alternative=f"Aspiring {alternative}" if alternative else "")
    return result


def check_requested_level(title: str, personal: dict) -> None:
    held = " ".join(
        str(item.get("position") or "")
        for item in personal.get("experience", [])
        if isinstance(item, dict)
    )
    saved = str((personal.get("profile") or {}).get("professional_title") or "")
    for word in _SENIORITY:
        if has_word(title, word) and not has_word(f"{held} {saved}", word):
            raise ValueError(f"The title claims a level you have not held: {word}.")


def generate_resume(
    job_description: str,
    confirmed_skills: list[str] | None = None,
    target_title: str | None = None,
    profile_type: str = "fresher",
):
    """Generate a tailored resume and report any skill gaps.

    target_title: set only for title-based generation. It replaces the
    professional title shown under the name in the resume header.
    """

    personal = load_personal_data()
    if target_title:
        check_requested_level(target_title, personal)
    ai_result = optimize_resume(
        job_description,
        profile_type,
        target_title or "",
        tuple(skill for skill in confirmed_skills or [] if isinstance(skill, str)),
    )

    # Keep one run-scoped project selection through generation and PDF review.
    snapshot = ai_result["context"].get("snapshot") or build_snapshot(profile_type)
    eligible = set(snapshot.of_type("project"))
    projects = [p for p in ai_result.get("projects", []) if p.get("id") in eligible]
    draft = {**ai_result["draft"], "projects": [
        p for p in ai_result["draft"].get("projects", []) if p.get("id") in eligible]}
    if "certifications" in draft:
        draft["certifications"] = restore_certifications(draft["certifications"], snapshot)
    if len(projects) != len(ai_result.get("projects", [])):
        diagnostics.override("projects", "unselected project removed")

    skill_match = ai_result["skill_match"]
    confirmed_skills = confirmed_skills or []

    missing_list = skill_match.get("missing_skills", [])

    if not isinstance(missing_list, list):
        missing_list = []

    missing_keys = {
        normalize_skill(skill)
        for skill in missing_list
        if isinstance(skill, str) and normalize_skill(skill)
    }

    invalid_confirmations = [
        skill
        for skill in confirmed_skills
        if not isinstance(skill, str)
        or not skill.strip()
        or normalize_skill(skill) not in missing_keys
    ]

    if invalid_confirmations:
        raise ValueError(
            "Confirmed skills must come from the missing-skills list: "
            + ", ".join(str(skill) for skill in invalid_confirmations)
        )

    # Deduplicate confirmations without changing their displayed spelling.
    confirmed_skills = unique_skills(confirmed_skills)

    # The reviewed draft is the source of truth; only confirmed skills are added.
    resume_skills = add_confirmed(draft["skills"], confirmed_skills)

    skill_gap_recommendations = build_skill_gap_recommendations(
        missing_skills=missing_list,
        resume_skills=resume_skills,
        projects=projects,
    )

    resume = build_resume(
        personal=personal,
        summary=ai_result["summary"],
        skills=resume_skills,
        projects=projects,
        draft=draft,
    )

    role_text = target_title or str((ai_result.get("analysis") or {}).get("role") or "")
    if any(word in role_text.casefold() for word in ("security", "cyber", "soc analyst")):
        resume.summary["focus"] = "security"

    # A requested title is the user's choice. Otherwise their own title stays,
    # unless it is empty or a student title that the checked headline improves.
    saved_title = str(resume.header.get("professional_title") or "").strip()
    if target_title:
        diagnostics.override("professional_title", "target title requested")
        resume.header["professional_title"] = target_title
    else:
        # The draft already holds the reviewed title (yours, or a truthful new one).
        if draft["headline"] == saved_title and saved_title:
            diagnostics.override("professional_title", "your saved title is kept")
        resume.header["professional_title"] = draft["headline"] or saved_title

    title_source = ("explicit" if target_title else
                    "saved" if resume.header["professional_title"] == saved_title else "draft")
    title_check = check_title(resume.header["professional_title"], title_source, snapshot,
                              ai_result["analysis"])
    if title_check["status"] == "unsupported" and title_source == "draft" and saved_title:
        resume.header["professional_title"] = saved_title
        title_check = check_title(saved_title, "saved", snapshot, ai_result["analysis"])

    # Title and confirmed skills belong to the same content version that is reviewed.
    printed = {"headline": str(resume.header["professional_title"] or ""),
               "skills": resume.skills}
    if any(draft.get(key) != value for key, value in printed.items()):
        draft = {**draft, **printed, "parent_id": draft["draft_id"],
                 "draft_id": uuid.uuid4().hex}

    validation = validate_resume(
        resume,
        source_experience=personal.get("experience", []),
    )

    if not validation["experience_unchanged"]:
        raise ValueError("Experience facts were changed. Resume stopped.")

    recruiter = recruiter_check(resume, ai_result["analysis"])

    return {
        "resume": resume,
        "analysis": ai_result["analysis"],
        "validation": validation,
        "recruiter_check": recruiter,
        "ats_score": ai_result["ats_score"],
        "skill_match": skill_match,
        "project_ranking": ai_result["project_ranking"],
        "skill_gap_recommendations": skill_gap_recommendations,
        "review": ai_result.get("review"),
        "title_check": title_check,
        "context": {
            **ai_result["context"],
            "draft": draft,
            "analysis": ai_result["analysis"],
            "profile_type": profile_type,
            "confirmed": confirmed_skills,
            "target_title": target_title or "",
            "title_check": title_check,
            "review": ai_result.get("review"),
            "findings": [
                {key: finding[key] for key in ("reviewer", "severity", "problem")}
                for finding in (ai_result.get("review") or {}).get("findings", [])
            ],
        },
    }
