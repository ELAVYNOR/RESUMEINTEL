# FILE: backend/ai/project_ranker.py
import json
from functools import partial
from pathlib import Path
from typing import Any

from backend.ai import diagnostics
from backend.ai.llm import generate_json
from backend.qito import scheduler
from backend.ai.keyword_guard import has_word
from backend.ai.matcher import MATCH_STRENGTH, PRIORITY_WEIGHT
from backend.ai.snapshot import eligible_projects
from backend.storage import docstore


ROOT_DIR = Path(__file__).resolve().parents[2]

PROJECTS_FILE = ROOT_DIR / "data" / "projects" / "projects.json"


PROJECT_RANK_PROMPT = """
You are an expert Technical Recruiter and ATS Resume Reviewer.

Your task is to evaluate ONE resume project against a Job Description.

IMPORTANT:

The Project JSON is the ONLY source of truth about the candidate's
actual project experience.

You MUST NOT assume technologies, skills, architecture, responsibilities,
or implementation details that are not explicitly present in the project.

For example:

If the project contains Python:
    Python experience may be matched.

If the project contains FastAPI:
    FastAPI / backend / API experience may be matched.

If the project contains MongoDB:
    MongoDB / NoSQL database experience may be matched.

If the project does NOT explicitly mention:
    Java
    C++
    Operating Systems
    Data Structures
    Algorithms
    Distributed Systems
    System Design
    SQL
    Docker

then you MUST NOT claim that the project demonstrates those skills.

----------------------------------------
SCORING
----------------------------------------

Score the project from 0 to 100.

Consider:

1. Explicit technology overlap       40%
2. Explicit skill overlap             25%
3. Explicit keyword/concept overlap   15%
4. Demonstrated project impact        10%
5. Project complexity                 10%

Only award points when there is evidence
in the Project JSON.

Do NOT increase the score simply because
a concept appears in the Job Description.

----------------------------------------
SEMANTIC MATCHING
----------------------------------------

Semantic matching is allowed only when the
project evidence genuinely supports the concept.

For example:

FastAPI can support:
- API development
- backend development

Gemini / Ollama can support:
- LLM
- Generative AI

Whisper can support:
- speech-to-text

FFmpeg can support:
- video processing

TensorFlow can support:
- machine learning

But:

FastAPI does NOT automatically mean:
- distributed systems
- microservices
- system design

Python does NOT automatically mean:
- algorithms
- data structures
- operating systems

MongoDB does NOT automatically mean:
- relational databases
- SQL

----------------------------------------
IMPORTANT FOR ATS
----------------------------------------

The goal is NOT to maximize the score.

The goal is to accurately identify how relevant
the project actually is to the job.

A project with a lower score is acceptable if
the project genuinely has fewer matching skills.

Never fabricate experience to improve ATS matching.

----------------------------------------
OUTPUT
----------------------------------------

Return ONLY valid JSON.

Return exactly:

{{
    "score": 0,
    "reason": "",
    "matched_skills": [],
    "matched_keywords": []
}}

The "reason" must be concise and evidence-based.

"matched_skills" must contain only skills that are
actually supported by the Project JSON.

"matched_keywords" must contain only concepts that
are actually supported by the Project JSON.

----------------------------------------
JOB DESCRIPTION
----------------------------------------

{job_description}

----------------------------------------
PROJECT
----------------------------------------

{project}

Remember:

The Project JSON is the ONLY source of truth.

Do not invent experience.
Do not assume missing technologies.
Do not keyword-stuff the project.
"""


def load_projects() -> list[dict[str, Any]]:
    """Load only projects the candidate selected for resume use."""
    return eligible_projects(docstore.read(PROJECTS_FILE))


def score_project(
    job_description: str,
    project: dict[str, Any]
) -> dict[str, Any]:

    prompt = PROJECT_RANK_PROMPT.format(
        job_description=job_description,
        project=json.dumps(project, ensure_ascii=False, separators=(",", ":"))
    )

    result = generate_json("project_score", prompt, max_output_tokens=1200)

    # Validate score ("85%", "85.0" -> 85).
    score = result.get("score", 0)

    if isinstance(score, str):
        score = score.strip().rstrip("%").strip()
    try:
        score = int(float(score)) if not isinstance(score, int) else score
    except (TypeError, ValueError):
        score = 0

    result["score"] = max(0, min(100, score))

    # Validate arrays
    if not isinstance(result.get("matched_skills"), list):
        result["matched_skills"] = []

    if not isinstance(result.get("matched_keywords"), list):
        result["matched_keywords"] = []

    if not isinstance(result.get("reason"), str):
        result["reason"] = ""

    return result


def _keyword_score(job_description: str, project: dict) -> int:
    """Simple overlap score, used when the AI call for a project fails."""
    terms = set(project.get("technologies", []) or []) | set(project.get("keywords", []) or [])
    hits = sum(1 for term in terms if isinstance(term, str) and has_word(job_description, term))
    return min(90, hits * 12)


def rank_projects(
    job_description: str
) -> dict[str, list[dict[str, Any]]]:

    projects = [
        p for p in (load_projects() or [])
        if isinstance(p, dict) and str(p.get("title") or "").strip()
    ]
    ranked: list[dict[str, Any]] = []
    failures: list[Exception] = []

    if projects:
        outcomes = scheduler.run_all({
            str(n): partial(score_project, job_description, project)
            for n, project in enumerate(projects)})

        for project, outcome in zip(projects, outcomes.values()):
            if outcome.error is None:
                result = outcome.value
            else:
                error = outcome.error
                failures.append(error)
                diagnostics.fallback(
                    "project_ranking", f"keyword score used ({type(error).__name__})"
                )
                result = {
                    "score": _keyword_score(job_description, project),
                    "reason": "", "matched_skills": [], "matched_keywords": [],
                }
            ranked.append({
                "title": str(project["title"]).strip(),
                "score": result["score"],
                "reason": result["reason"],
                "matched_skills": result["matched_skills"],
                "matched_keywords": result["matched_keywords"],
                "featured": bool(project.get("featured")),
            })

    # Every call failed (bad key, outage): report it instead of guessing.
    if failures and len(failures) == len(ranked):
        raise failures[0]

    ranked.sort(
        key=lambda x: (
            x["score"],
            x["featured"],
            len(x["matched_skills"]),
            len(x["matched_keywords"]),
        ),
        reverse=True,
    )

    return {"ranked_projects": ranked, "top_projects": ranked[:3]}


# --------------------------------------------------
# Stage 2: ranking from the evidence-linked match report
# --------------------------------------------------

def rank_entities(kind: str, job, report, snapshot) -> list[dict]:
    """Rank records by requirement priority and cited evidence strength."""
    requirements = {requirement.id: requirement for requirement in job.requirements}
    total = sum(PRIORITY_WEIGHT[r.priority] for r in job.requirements) or 1.0
    ranked = []
    for entity_id in snapshot.of_type(kind):
        record = snapshot.entities[entity_id]["record"]
        own_evidence = snapshot.evidence_ids(entity_id)
        points, matched, terms = 0.0, [], []
        for match in report.matches:
            if own_evidence.intersection(match.evidence_ids):
                requirement = requirements[match.requirement_id]
                points += PRIORITY_WEIGHT[requirement.priority] * MATCH_STRENGTH[match.match_type]
                matched.append(f"{requirement.term or requirement.text} ({match.match_type})")
                if match.match_type == "direct" and requirement.term:
                    terms.append(requirement.term)
        saved = record.get("keywords")
        saved = saved.split(",") if isinstance(saved, str) else saved or []
        named = {str(word).strip().casefold() for word in saved} if isinstance(saved, list) else set()
        keywords = [r.term for r in job.requirements
                    if r.term and r.term.casefold() in named]
        ranked.append({
            "id": entity_id,
            "title": str(record.get("title") or record.get("position") or "").strip(),
            "score": round(100 * points / total),
            "reason": "Supports: " + ", ".join(matched) if matched else "No requirement matched.",
            "matched_skills": terms,
            "matched_keywords": keywords,
            "featured": bool(record.get("featured")),
        })
    ranked.sort(
        key=lambda item: (
            item["score"], len(item["matched_skills"]), len(item["matched_keywords"]),
            item["featured"]
        ),
        reverse=True,
    )
    return ranked


def coverage(entity_ids: list[str], job, report, snapshot) -> int:
    """Share of weighted requirements supported by the selected records."""
    owned = (
        set().union(*(snapshot.evidence_ids(entity_id) for entity_id in entity_ids))
        if entity_ids else set()
    )
    priority = {requirement.id: PRIORITY_WEIGHT[requirement.priority]
                for requirement in job.requirements}
    got = sum(
        priority[match.requirement_id] * MATCH_STRENGTH[match.match_type]
        for match in report.matches
        if owned.intersection(match.evidence_ids)
    )
    return round(100 * got / (sum(priority.values()) or 1.0))