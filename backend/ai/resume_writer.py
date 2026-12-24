# backend/ai/resume_writer.py
"""Stage 3: write the whole resume in one call, then check every claim.

Rejected parts are asked for once more. Anything still unusable is filled from
the saved records and labelled as a fallback.
"""
import re

from backend.ai import diagnostics
from backend.ai.keyword_guard import BANNED_WORDS, has_word, job_terms, proper_case, similar
from backend.ai.llm import generate_json
from backend.ai.project_rewriter import check_bullets
from backend.ai.summary_generator import is_valid_summary
from backend.resume.tailor import headline_problem


def empty_state() -> dict:
    return {"headline": None, "summary": None, "bullets": {}, "achievements": {},
            "problems": []}


def saved_lines(snapshot, entity_id: str) -> list:
    """(text, evidence id) for the saved bullets of a project or a job."""
    wanted = ("highlights.", "responsibilities.")
    return [(e.text, e.id) for e in snapshot.evidence(entity_id)
            if e.field_path.startswith(wanted)]


def needed(snapshot, entity_id: str) -> int:
    """Bullets to ask for: the budget, but never more than the saved facts."""
    kind = snapshot.entities[entity_id]["type"]
    budget = snapshot.budget["bullets_per_project" if kind == "project"
                             else "bullets_per_experience"]
    return min(budget, max(1, len(saved_lines(snapshot, entity_id))))


def pending(snapshot, plan: dict, state: dict) -> dict:
    ids = [i for i in plan["projects"] + plan["experience"]
           if len(state["bullets"].get(i, [])) < needed(snapshot, i)]
    return {"headline": state["headline"] is None, "summary": state["summary"] is None,
            "bullets": {i: needed(snapshot, i) for i in ids},
            "achievements": [i for i in plan["achievements"] if i not in state["achievements"]]}


def write(job, snapshot, plan: dict, state: dict) -> dict:
    """One model call for whatever is still missing."""
    wanted = pending(snapshot, plan, state)

    def records(ids):
        return [{"id": i,
                 "title": str(snapshot.entities[i]["record"].get("title")
                              or snapshot.entities[i]["record"].get("position") or ""),
                 "current": not snapshot.entities[i]["record"].get("end_date"),
                 "evidence": [{"id": e.id, "text": e.text} for e in snapshot.evidence(i)]}
                for i in ids]

    data = {
        "job": job.model_dump(include={"role", "level", "domain", "requirements",
                                       "responsibilities"}),
        "positioning": plan["positioning"],
        "candidate_level": snapshot.contract.profile_type,
        "budget": snapshot.budget,
        "requested": wanted,
        "projects": records([i for i in wanted["bullets"] if i in plan["projects"]]),
        "experience": records([i for i in wanted["bullets"] if i in plan["experience"]]),
        "achievements": records(wanted["achievements"]),
        "background": [{"id": e.id, "text": e.text} for e in snapshot.contract.evidence
                       if e.source_type in ("profile", "education", "skill")
                       or e.entity_id in plan["projects"] + plan["experience"]],
        "rejected": state["problems"][-12:],
    }
    return generate_json("resume_drafting", data=data, max_output_tokens=5000)


def _summary_problem(item: dict, snapshot, analysis: dict) -> str:
    text = " ".join(str(item.get("text", "")).split())
    ids = item.get("evidence_ids") or []
    if not ids or not set(ids) <= snapshot.evidence_ids():
        return "summary cites unknown or no evidence"
    budget = snapshot.budget
    if not is_valid_summary(text, budget["summary_min_words"], budget["summary_max_words"]):
        return (f"summary must be 2 sentences of {budget['summary_min_words']} to "
                f"{budget['summary_max_words']} words without filler words")
    evidence = " ".join(e.text + " " + " ".join(e.technologies)
                        for e in snapshot.contract.evidence)
    wrong = [t for t in job_terms(analysis, ("skills", "inferred_skills"))
             if has_word(text, t) and not has_word(evidence, t)]
    wrong += [n for n in re.findall(r"\d+", text) if n not in evidence]
    return f"summary has unsupported items: {wrong}" if wrong else ""


def review(answer: dict, snapshot, plan: dict, analysis: dict, state: dict) -> dict:
    """Accept what passes the checks; record why the rest was rejected."""
    problems = []
    title = answer.get("headline")
    if state["headline"] is None and title:
        why = headline_problem(title.get("text"), snapshot, analysis)
        if not why and not set(title.get("evidence_ids") or []) <= snapshot.evidence_ids():
            why = "headline cites unknown evidence"
        if why:
            problems.append(why)
        else:
            state["headline"] = {"text": proper_case(" ".join(title["text"].split())),
                                 "evidence_ids": title.get("evidence_ids", [])}

    summary = answer.get("summary")
    if state["summary"] is None and summary:
        why = _summary_problem(summary, snapshot, analysis)
        if why:
            problems.append(why)
        else:
            state["summary"] = {"text": " ".join(summary["text"].split()),
                                "evidence_ids": summary["evidence_ids"]}

    drafted = {item["id"]: item["bullets"]
               for key in ("projects", "experience") for item in answer.get(key, [])}
    for entity_id in plan["projects"] + plan["experience"]:
        if entity_id not in drafted:
            continue
        taken = [b["text"] for other, items in state["bullets"].items()
                 if other != entity_id for b in items]
        good, why = check_bullets(drafted[entity_id], entity_id, snapshot, analysis,
                                  needed(snapshot, entity_id), taken)
        if len(good) >= len(state["bullets"].get(entity_id, [])):
            state["bullets"][entity_id] = good
        if len(good) < needed(snapshot, entity_id):
            problems += why or [f"{entity_id}: needs {needed(snapshot, entity_id)} bullets"]

    for item in answer.get("achievements", []):
        entity_id, text = item["id"], " ".join(item["description"].split())
        if entity_id not in plan["achievements"]:
            continue
        own = snapshot.evidence_ids(entity_id)
        numbers = [n for n in re.findall(r"\d+", text) if n not in snapshot.text_of(entity_id)]
        if (text and set(item["evidence_ids"]) <= own and item["evidence_ids"] and not numbers
                and not any(has_word(text, word) for word in BANNED_WORDS)):
            state["achievements"][entity_id] = {"text": text,
                                                "evidence_ids": item["evidence_ids"]}
        else:
            problems.append(f"{entity_id}: achievement is not supported")

    if problems:
        diagnostics.validation_failure("resume_draft", [f"rejected:{len(problems)}"])
    state["problems"] = problems
    return state


def fill_bullets(snapshot, entity_id: str, state: dict) -> list:
    """The accepted bullets, topped up from the saved text (labelled)."""
    bullets = list(state["bullets"].get(entity_id, []))
    written = len(bullets)
    for text, evidence_id in saved_lines(snapshot, entity_id):
        if len(bullets) >= needed(snapshot, entity_id):
            break
        if not any(similar(text, b["text"]) for b in bullets):
            bullets.append({"text": proper_case(text.rstrip(" .")), "evidence_ids": [evidence_id]})
    if len(bullets) > written:
        kind = snapshot.entities[entity_id]["type"]
        diagnostics.fallback(f"{kind}_bullets", f"{len(bullets) - written} saved line(s) used")
    return bullets