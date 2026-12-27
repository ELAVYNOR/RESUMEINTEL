# backend/ai/strategy.py
"""Stage 3: decide what the resume will contain before any prose is written."""
from backend.ai import diagnostics
from backend.ai.budget import BudgetExhausted
from backend.ai.contracts import RETRIEVAL_ONLY, ResumePlan
from backend.ai.json_contract import ContractError
from backend.ai.llm import generate_json
from backend.resume.skill_selector import plan_skills

SECTION_ORDER = {
    "fresher": ["summary", "education", "skills", "experience", "projects",
                "certifications", "achievements"],
    "experienced": ["summary", "experience", "skills", "projects", "education",
                    "certifications"],
}


def _record(snapshot, entity_id: str) -> dict:
    return {"id": entity_id,
            "title": str(snapshot.entities[entity_id]["record"].get("title")
                         or snapshot.entities[entity_id]["record"].get("position") or ""),
            "evidence": [{"id": e.id, "text": e.text}
                         for e in snapshot.evidence(entity_id)]}


def _checker(snapshot):
    kinds = {"projects": "project", "certifications": "certification",
             "achievements": "achievement"}
    budget = snapshot.budget

    def check(answer):
        problems = []
        for field, kind in kinds.items():
            ids = [i["id"] if isinstance(i, dict) else i for i in answer.get(field, [])]
            if any(i not in snapshot.of_type(kind) for i in ids):
                problems.append(f"{field}: unknown_id")
            if len(ids) != len(set(ids)):
                problems.append(f"{field}: duplicate_id")
        if len(answer["projects"]) > budget["max_projects"]:
            problems.append("projects: over_budget")
        if not answer["projects"] and snapshot.of_type("project") and budget["max_projects"]:
            problems.append("projects: none_selected")
        for category, names in answer["skills"].items():
            allowed = set(snapshot.skill_pool.get(category, []))
            if any(name not in allowed for name in names):
                problems.append("skills: not_in_candidate_pool")
        if problems:
            raise ContractError("The plan used records or skills that do not exist.",
                                sorted(set(problems)))

    return check


def default_plan(snapshot, ranking: list[dict], positioning: str) -> dict:
    """Plan built from the ranking alone, used when the model's plan is unusable."""
    return {
        "target_positioning": positioning,
        "projects": [{"id": r["id"], "reason": r["reason"]}
                     for r in ranking[:snapshot.budget["max_projects"]]],
        "skills": {},
        "certifications": snapshot.of_type("certification"),
        "achievements": snapshot.of_type("achievement"),
    }


def _featured_first(snapshot, kind: str, chosen: list, limit: int) -> list:
    """Records the user marked as featured lead the section and count toward its limit."""
    pinned = [i for i in snapshot.of_type(kind)
              if snapshot.entities[i]["record"].get("featured") is True]
    return (pinned + [i for i in chosen if i not in pinned])[:limit]


def build_plan(job, report, snapshot, ranking: list[dict], analysis: dict):
    """Return (ResumePlan, details). details has the chosen ids by section."""
    budget = snapshot.budget
    data = {
        "job": job.model_dump(include={"role", "level", "domain", "requirements",
                                       "responsibilities"}, exclude=RETRIEVAL_ONLY),
        "matches": [m.model_dump() for m in report.matches],
        "projects": [{**_record(snapshot, r["id"]), "rank": i + 1, "why": r["reason"]}
                     for i, r in enumerate(ranking)],
        "experience": [_record(snapshot, i) for i in snapshot.of_type("experience")],
        "skill_pool": snapshot.skill_pool,
        "certifications": [_record(snapshot, i) for i in snapshot.of_type("certification")],
        "achievements": [_record(snapshot, i) for i in snapshot.of_type("achievement")],
        "budget": budget,
        "profile_type": snapshot.contract.profile_type,
    }
    try:
        answer = generate_json("resume_planning", data=data, max_output_tokens=2500,
                               check=_checker(snapshot))
    except BudgetExhausted:
        raise
    except (ContractError, RuntimeError) as error:
        diagnostics.fallback("resume_plan", f"plan built from ranking ({type(error).__name__})")
        answer = default_plan(snapshot, ranking, job.role)

    projects = [p["id"] for p in answer["projects"]]
    for ranked in ranking:                      # the user's minimum, if one is set
        if len(projects) >= budget["min_projects"]:
            break
        if ranked["id"] not in projects:
            projects.append(ranked["id"])
            diagnostics.override("projects", "added to meet min_projects preference")

    skills = plan_skills(answer["skills"], snapshot, job, report)
    details = {
        "projects": projects,
        "certifications": _featured_first(snapshot, "certification", answer.get("certifications", []),
                                          budget["max_certifications"]),
        "achievements": _featured_first(snapshot, "achievement", answer.get("achievements", []),
                                        budget["max_achievements"]),
        "experience": snapshot.of_type("experience"),   # employment is never hidden
        "skills": skills,
        "positioning": answer["target_positioning"],
        "omissions": answer.get("omissions", []),
    }
    evidence_ids = sorted({i for m in report.matches for i in m.evidence_ids})
    plan = ResumePlan(
        run_id=diagnostics.run_id(), provenance="resume_planning", status="optimized",
        target_positioning=answer["target_positioning"],
        # The two templates keep their fixed section order.
        section_order=SECTION_ORDER[snapshot.contract.profile_type],
        selected_entity_ids=(projects + details["experience"]
                             + details["certifications"] + details["achievements"]),
        evidence_ids=evidence_ids,
        keyword_mapping={k["keyword"]: k["evidence_ids"]
                         for k in answer.get("keyword_mapping", [])
                         if set(k["evidence_ids"]) <= snapshot.evidence_ids()},
        layout_budget=budget,
    )
    return plan, details
