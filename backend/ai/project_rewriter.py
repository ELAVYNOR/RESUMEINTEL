import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.ai.analyzer import analyze, with_context
from backend.storage import docstore
from backend.ai.keyword_guard import (
    MAX_BULLETS,
    display_technologies,
    fallback_bullets,
    proper_case,
    usable_keywords,
    validate_bullets,
)

ROOT_DIR = Path(__file__).resolve().parents[2]
PROJECTS_FILE = ROOT_DIR / "data" / "projects" / "projects.json"

PROJECT_REWRITE_PROMPT = """
You are a Senior Technical Recruiter and Staff Software Engineer at Google.
Rewrite project bullets so they pass both an ATS keyword filter and a 6-second
engineering hiring manager scan.

TASK
Write exactly 3 concise, high-impact engineering bullets for the project below,
tailored to the target job description.

BULLET STRUCTURE (Action + Architecture + Impact)
- 16 to 28 words per bullet.
- Start with a strong systems-engineering verb: Engineered, Architected, Built,
  Automated, Integrated, Optimized, Designed, Deployed, or Implemented.
- Specify the technical mechanism (APIs, pipelines, data stores, models) and
  the concrete outcome or capability.
- Never use empty fluff: leveraged, spearheaded, orchestrated, utilized,
  synergy, seamless, cutting-edge, innovative, state-of-the-art, or passionate.

STRICT GROUNDING RULES
- Use ONLY facts, tools, architecture details, and metrics present in PROJECT DATA.
- NEVER invent numbers, latency figures, user counts, or technologies not in PROJECT DATA.
- If metrics exist in PROJECT DATA, include them accurately.

KEYWORD ALIGNMENT
- Naturally weave 1 to 2 of these verified job keywords into each bullet:
  {keywords}
- Use exact capitalization (e.g., FastAPI, PostgreSQL, Vertex AI, RAG, LangGraph).

{critique_block}

OUTPUT
Return valid JSON only: {{"highlights": ["bullet 1", "bullet 2", "bullet 3"]}}

JOB DESCRIPTION
{job_description}

PROJECT DATA (only source of truth)
{project}
"""


def load_projects():
    return docstore.read(PROJECTS_FILE)


def _parse_highlights(response: str) -> list:
    response = response.replace("```json", "").replace("```", "").strip()
    start = response.find("{")
    end = response.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("LLM did not return valid JSON.")

    result = json.loads(response[start:end + 1])
    highlights = result.get("highlights")
    if not isinstance(highlights, list):
        raise ValueError("LLM returned invalid highlights list.")
    return [str(value).strip() for value in highlights if str(value).strip()]


def rewrite_project(
    job_description: str,
    project: dict,
    analysis: dict,
    evidence: list[str],
    critiques: list[str],
) -> list:
    """Write ONE draft. The graph's critic node validates it."""
    project_data = {
        "title": proper_case(project.get("title", "")),
        "technologies": project.get("technologies", []),
        "highlights": project.get("highlights", []),
        "architecture": project.get("architecture", ""),
        "metrics": project.get("metrics", []),
        "matched_evidence_chunks": evidence,
    }
    critique_block = ""
    if critiques:
        critique_block = (
            "PREVIOUS DRAFT REJECTED - FIX THESE ISSUES:\n- "
            + "\n- ".join(critiques)
        )
    prompt = PROJECT_REWRITE_PROMPT.format(
        keywords=", ".join(usable_keywords(project, analysis)) or "(none)",
        critique_block=critique_block,
        job_description=job_description,
        project=json.dumps(project_data, indent=1, ensure_ascii=False),
    )
    return _parse_highlights(analyze(prompt, json_mode=True, max_output_tokens=700))


def draft_projects(
    job_description: str,
    projects: list,
    analysis: dict,
    evidence_map: dict,
    critiques: dict,
) -> tuple[dict, dict]:
    """Draft the given projects in parallel. Returns (drafts, errors) by title."""
    drafts, errors = {}, {}
    if not projects:
        return drafts, errors
    with ThreadPoolExecutor(max_workers=len(projects)) as pool:
        futures = {
            project["title"]: pool.submit(
                with_context(rewrite_project),
                job_description,
                project,
                analysis,
                evidence_map.get(project["title"], []),
                critiques.get(project["title"], []),
            )
            for project in projects
        }
        for title, future in futures.items():
            try:
                drafts[title] = future.result()
            except (RuntimeError, ValueError) as err:
                errors[title] = [f"JSON parse/API error: {err}"]
    return drafts, errors


def rewrite_projects(job_description: str, top_projects: list, analysis: dict | None = None):
    """Single pass with validation, used by /ai/rewrite-projects and scripts."""
    analysis = analysis or {}
    wanted = [r.get("title") for r in top_projects or [] if isinstance(r, dict)]
    saved = {
        str(p.get("title") or "").strip(): p
        for p in (load_projects() or []) if isinstance(p, dict)
    }
    selected = [{**saved[t], "title": t} for t in wanted if t in saved]
    drafts, _ = draft_projects(job_description, selected, analysis, {}, {})

    results = []
    for project in selected:
        bullets, _ = validate_bullets(drafts.get(project["title"], []), project, analysis)
        for extra in fallback_bullets(project):
            if len(bullets) >= MAX_BULLETS:
                break
            if extra not in bullets:
                bullets.append(extra)
        results.append({
            **project,
            "title": proper_case(project["title"]),
            "highlights": bullets,
            "display_technologies": display_technologies(project, analysis),
        })
    return results
