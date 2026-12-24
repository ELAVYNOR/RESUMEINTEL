# backend/resume/tailor.py
"""Truthful tailoring: headline and order of experience. No facts are changed."""
import re

from backend.ai.keyword_guard import has_word, job_terms

_SHORT = (
    ("Bachelor of Technology", "B.Tech"), ("Bachelor of Engineering", "B.E."),
    ("Master of Technology", "M.Tech"), ("Master of Computer Applications", "MCA"),
    ("Bachelor of Computer Applications", "BCA"), ("Artificial Intelligence", "AI"),
    ("Machine Learning", "ML"), ("Computer Science", "CS"),
)


def _short(text: str) -> str:
    for long, short in _SHORT:
        text = re.sub(long, short, text, flags=re.IGNORECASE)
    return text.strip()


def _newest_first(experience: list) -> list:
    return sorted(
        experience or [],
        key=lambda e: (not e.get("end_date"), str(e.get("start_date") or "")),
        reverse=True,
    )


def headline(saved: str, role: str, education: list, experience: list, profile_type: str) -> str:
    saved = str(saved or "").strip()
    if saved and "student" not in saved.casefold():
        return saved

    if profile_type == "experienced":
        for item in _newest_first(experience):
            position = str(item.get("position") or item.get("role") or "").strip()
            if position and "intern" not in position.casefold():
                return position
        return saved

    role = str(role or "").strip()
    if not role or len(role) > 45 or not education:
        return saved
    latest = max(education, key=lambda e: str(e.get("end_date") or ""))
    degree = _short(str(latest.get("degree") or ""))
    field = _short(str(latest.get("specialization") or ""))
    year = str(latest.get("end_date") or "")[:4]
    study = f"{degree} ({field})" if degree and field else degree or field
    if not study:
        return saved
    return f"{role} | {study}" + (f", {year}" if year else "")


def display_title(saved: str, written: str, analysis: dict, education: list,
                  experience: list, profile_type: str) -> str:
    """The title under the name: the user's own, unless empty or a student title."""
    saved = str(saved or "").strip()
    if written and (not saved or "student" in saved.casefold()):
        return written
    return headline(saved, (analysis or {}).get("role"), education, experience, profile_type)


def order_experience(experience: list, analysis: dict) -> list:
    """Newest job first; inside a job, bullets that match the job come first."""
    terms = job_terms(analysis)
    result = []
    for item in _newest_first(experience):
        item = dict(item)
        text = item.get("responsibilities")
        if isinstance(text, str) and terms:
            lines = [line.strip() for line in text.split("\n") if line.strip()]
            lines.sort(key=lambda line: -sum(has_word(line, t) for t in terms))
            item["responsibilities"] = "\n".join(lines)
        result.append(item)
    return result

_SENIORITY = ("senior", "lead", "principal", "staff", "head", "architect", "manager",
              "expert", "specialist", "director")
_JOB_NOUNS = ("engineer", "developer", "analyst", "scientist", "consultant", "administrator")
_LEARNER = ("student", "undergraduate", "graduate", "intern", "aspiring", "fresher",
            "b.tech", "b.e.", "bca", "mca", "m.tech")


def headline_problem(text: str, snapshot, analysis: dict) -> str:
    """Why this headline would claim too much, or "" when it is truthful."""
    text = " ".join(str(text or "").split())
    if not text or len(text) > 90:
        return "headline must be 1 to 90 characters"
    held = " ".join(
        [str(snapshot.entities[i]["record"].get("position") or "")
         for i in snapshot.of_type("experience")]
        + [str(snapshot.entities.get("profile", {}).get("record", {}).get("professional_title", ""))]
    ).casefold()
    low = text.casefold()
    for word in _SENIORITY:
        if has_word(low, word) and not has_word(held, word):
            return f"headline claims seniority: {word}"
    if (any(has_word(low, noun) and not has_word(held, noun) for noun in _JOB_NOUNS)
            and not any(word in low for word in _LEARNER)):
        return "headline names a position the candidate has not held"
    evidence = " ".join(e.text + " " + " ".join(e.technologies)
                        for e in snapshot.contract.evidence)
    unsupported = [t for t in job_terms(analysis, ("skills", "inferred_skills"))
                   if has_word(low, t) and not has_word(evidence, t)]
    if unsupported:
        return f"headline names unsupported skills: {unsupported}"
    numbers = [n for n in re.findall(r"\d+", text) if n not in evidence]
    return f"headline has numbers not in the records: {numbers}" if numbers else ""
