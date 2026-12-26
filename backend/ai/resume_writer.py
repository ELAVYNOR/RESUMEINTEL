# backend/ai/resume_writer.py
"""Stage 3: write the whole resume in one call, then check every claim.

Rejected parts are asked for once more. Anything still unusable is filled from
the saved records and labelled as a fallback.
"""
import re
from datetime import date
from functools import partial

from backend.ai import diagnostics
from backend.ai.contracts import RETRIEVAL_ONLY
from backend.ai.keyword_guard import BANNED_WORDS, has_word, job_terms, proper_case, similar
from backend.ai.llm import generate_json
from backend.ai.project_rewriter import check_bullets
from backend.ai.summary_generator import is_valid_summary
from backend.qito import scheduler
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


# Emphasis only: no guidance may add a claim.
LEVEL_GUIDANCE = {
    "intern": "Early-career candidate: lead with recorded projects, coursework and skills. "
              "Do not imply professional experience that is not recorded.",
    "fresher": "Early-career candidate: lead with recorded projects, coursework and skills. "
               "Do not imply professional experience that is not recorded.",
    "junior": "Junior professional: emphasise recorded hands-on contributions and tools. "
              "Do not imply ownership or leadership the evidence does not state.",
    "experienced": "Experienced professional: lead with the recorded work most relevant to "
                   "the job and keep projects as support.",
    "senior": "Senior professional: show scope, design decisions and leadership only where "
              "the evidence states them.",
    "career_transition": "Career change: connect transferable work to the target role using "
                         "recorded facts only. Do not relabel past duties as target-role work.",
}
_BULLET_TOKENS, _ITEM_TOKENS = 90, 150
COMBINED_OUTPUT_TOKENS = 5000


# Candidate-level classification uses saved labels, dates, and evidence only.
_INTERNSHIP = re.compile(r"\b(intern|internship|trainee|apprentice(ship)?)\b", re.I)
_SENIOR_TITLE = re.compile(
    r"\b(senior|sr|lead|principal|staff|head|manager|architect|director)\b", re.I)
_JUNIOR_TITLE = re.compile(r"\b(junior|jr|associate|graduate|entry)\b", re.I)
_LEADING = re.compile(r"\b(led|mentored|managed|architected|headed|supervised|directed)\b", re.I)
_CHANGING = re.compile(r"transition|career (change|switch)", re.I)
_GENERIC = frozenset(
    "senior junior lead principal staff head associate intern internship trainee "
    "engineer developer analyst manager specialist consultant officer "
    "executive assistant and of the".split())
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _month(value, last: bool = False) -> int | None:
    """A saved date as a month number; None when it cannot be read."""
    text = str(value or "").strip().casefold()
    if text in ("present", "current", "now", "ongoing"):
        today = date.today()
        return today.year * 12 + today.month - 1
    year = re.search(r"(19|20)\d\d", text)
    if not year:
        return None
    numeric = re.search(r"(19|20)\d\d[-/](\d{1,2})\b", text)
    named = next((n for n, name in enumerate(_MONTHS, 1) if name in text), None)
    month = int(numeric.group(2)) if numeric else named or (12 if last else 1)
    return int(year.group()) * 12 + min(max(month, 1), 12) - 1


def _recorded_years(records: list) -> float | None:
    """Years covered by saved job dates, counting overlapping jobs once."""
    now = _month("present")
    months: set[int] = set()
    for record in records:
        start = _month(record.get("start_date"))
        end = _month(record.get("end_date"), True) if record.get("end_date") else now
        if start is None or end is None or start > end or start > now:
            return None
        months.update(range(start, min(end, now) + 1))
    return len(months) / 12 if months else None


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{2,}", str(text).casefold())) - _GENERIC


def _changes_career(job, snapshot, jobs: list, matched) -> bool:
    """True only when no job record relates to the target while other records do."""
    terms = [n for r in job.requirements for n in [r.term, *r.aliases] if n]
    if not terms:
        return False

    def related(ids) -> bool:
        for entity_id in ids:
            if matched and matched & snapshot.evidence_ids(entity_id):
                return True
            text = " ".join(e.text + " " + " ".join(e.technologies)
                            for e in snapshot.evidence(entity_id))
            if any(has_word(text, term) for term in terms):
                return True
        return False

    target = _words(getattr(job, "role", ""))
    titles = set()
    for entity_id in jobs:
        record = snapshot.entities[entity_id]["record"]
        titles |= _words(record.get("position") or record.get("role") or "")
    others = [i for i in snapshot.entities if i not in jobs]
    return not target & titles and not related(jobs) and related(others)


def candidate_level(job, snapshot, matched=frozenset()) -> str:
    """Infer level from candidate records, never from the job's demands."""
    profile = next((e["record"] for e in snapshot.entities.values()
                    if e["type"] == "profile"), {})
    stated_level = str(profile.get("career_level") or "")
    found = re.search(r"\d+(?:\.\d+)?", str(profile.get("years_of_experience") or ""))
    stated = (float(found.group()) if found
              and not str(profile.get("years_of_experience")).strip().startswith("-") else None)
    jobs = snapshot.of_type("experience")
    professional, internships = [], []
    for entity_id in jobs:
        record = snapshot.entities[entity_id]["record"]
        label = " ".join(str(record.get(k) or "")
                         for k in ("position", "role", "employment_type"))
        (internships if _INTERNSHIP.search(label) else professional).append(entity_id)

    if not professional and not stated:
        return "intern" if internships else "fresher"
    if _CHANGING.search(stated_level) or (
            professional and _changes_career(job, snapshot, professional, set(matched))):
        return "career_transition"

    records = [snapshot.entities[i]["record"] for i in professional]
    years = stated if stated is not None else _recorded_years(records)
    titles = " ".join(str(r.get("position") or r.get("role") or "") for r in records)
    leads = bool(_LEADING.search(" ".join(snapshot.text_of(i) for i in professional)))
    senior_title = bool(_SENIOR_TITLE.search(titles + " " + stated_level))
    if senior_title and (leads or (years is not None and years >= 4)):
        return "senior"
    if years is not None and years >= 7 and (leads or years >= 10):
        return "senior"
    if _JUNIOR_TITLE.search(titles + " " + stated_level) and (years is None or years < 4):
        return "junior"
    if years is None:
        studying = any((_month(snapshot.entities[i]["record"].get("end_date"), True) or 0)
                       > _month("present") for i in snapshot.of_type("education"))
        return "junior" if studying else "experienced"
    return "junior" if years < 3 and not leads else "experienced"


def _size(snapshot, ids) -> int:
    return sum(needed(snapshot, i) * _BULLET_TOKENS for i in ids)


def generation_groups(snapshot, plan: dict, wanted: dict, split: bool) -> list[dict]:
    """One combined request unless it is too large or a combined answer just failed."""
    ids = list(wanted["bullets"])
    total = (_size(snapshot, ids)
             + _ITEM_TOKENS * (1 + len(wanted["achievements"])))
    if not split and total <= COMBINED_OUTPUT_TOKENS:
        return [wanted]
    empty = {"headline": False, "summary": False, "bullets": {}, "achievements": []}
    groups = []
    if wanted["headline"] or wanted["summary"] or wanted["achievements"]:
        groups.append({**empty, **{k: wanted[k] for k in ("headline", "summary",
                                                          "achievements")}})
    for section in ("projects", "experience"):
        chunk = {}
        for i in (i for i in ids if i in plan[section]):
            if chunk and _size(snapshot, [*chunk, i]) > COMBINED_OUTPUT_TOKENS:
                groups.append({**empty, "bullets": chunk})
                chunk = {}
            chunk[i] = wanted["bullets"][i]
        if chunk:
            groups.append({**empty, "bullets": chunk})
    return groups or [wanted]


def _draft_call(job, snapshot, plan: dict, state: dict, wanted: dict, level: str,
                whole: bool) -> dict:
    def records(ids):
        return [{"id": i,
                 "title": str(snapshot.entities[i]["record"].get("title")
                              or snapshot.entities[i]["record"].get("position") or ""),
                 "current": (snapshot.entities[i]["type"] == "experience"
                             and not snapshot.entities[i]["record"].get("end_date")),
                 "evidence": [{"id": e.id, "text": e.text} for e in snapshot.evidence(i)]}
                for i in ids]

    projects = records([i for i in wanted["bullets"] if i in plan["projects"]])
    experience = records([i for i in wanted["bullets"] if i in plan["experience"]])
    achievements = records(wanted["achievements"])
    sent = {e["id"] for record in projects + experience + achievements
            for e in record["evidence"]}
    planned = (plan["projects"] + plan["experience"]
               if whole or wanted["headline"] or wanted["summary"] else [])
    data = {
        "job": job.model_dump(include={"role", "level", "domain", "requirements",
                                       "responsibilities"}, exclude=RETRIEVAL_ONLY),
        "positioning": plan["positioning"],
        "candidate_level": snapshot.contract.profile_type,
        "budget": snapshot.budget,
        "requested": wanted,
        "projects": projects,
        "experience": experience,
        "achievements": achievements,
        "background": [{"id": e.id, "text": e.text} for e in snapshot.contract.evidence
                       if (e.source_type in ("profile", "education", "skill")
                           or e.entity_id in planned)
                       and e.id not in sent],
        "rejected": state["problems"][-12:],
    }
    unused = {"skill." + name for name, asked in (
        ("professional_title", wanted["headline"]), ("summary_writing", wanted["summary"]),
        ("project_rewriting", projects), ("experience_rewriting", experience),
        ("achievement_writing", achievements)) if not asked}
    return generate_json("resume_drafting", LEVEL_GUIDANCE[level], data=data,
                         max_output_tokens=COMBINED_OUTPUT_TOKENS, skip=frozenset(unused))


def _objects(value):
    return (item for item in value if isinstance(item, dict)) if isinstance(value, list) else ()


def merge_answers(answers: list, plan: dict | None = None) -> dict:
    """Keep only requested content, once per entity and distinct saved line."""
    merged: dict = {}
    bullets: dict = {}
    achievements: dict = {}
    for wanted, answer in answers:
        if not isinstance(answer, dict):
            continue
        for key in ("headline", "summary"):
            item = answer.get(key)
            if (wanted[key] and key not in merged and isinstance(item, dict)
                    and isinstance(item.get("text"), str) and item["text"].strip()):
                merged[key] = item
        for section in ("projects", "experience"):
            for item in _objects(answer.get(section)):
                entity_id = item.get("id")
                if (not isinstance(entity_id, str) or entity_id not in wanted["bullets"]
                        or (plan is not None and entity_id not in plan.get(section, []))):
                    continue
                kept = bullets.setdefault(entity_id, (section, {}))[1]
                for bullet in _objects(item.get("bullets")):
                    text = (" ".join(bullet["text"].split())
                            if isinstance(bullet.get("text"), str) else "")
                    if text:
                        kept.setdefault(text.rstrip(" .").casefold(), bullet)
        for item in _objects(answer.get("achievements")):
            entity_id = item.get("id")
            if (entity_id in wanted["achievements"]
                    and isinstance(item.get("description"), str)
                    and item["description"].strip()):
                achievements.setdefault(entity_id, item)
    for entity_id, (section, kept) in bullets.items():
        if kept:
            merged.setdefault(section, []).append(
                {"id": entity_id, "bullets": list(kept.values())})
    if achievements:
        merged["achievements"] = list(achievements.values())
    return merged


def write(job, snapshot, plan: dict, state: dict) -> dict:
    """Ask for whatever is still missing, combined when that is safe."""
    wanted = pending(snapshot, plan, state)
    level = candidate_level(job, snapshot, plan.get("matched_evidence") or ())
    groups = generation_groups(snapshot, plan, wanted, state.get("split", False))
    diagnostics.note("generation", {"level": level, "calls": len(groups)})
    if len(groups) == 1:
        answer = _draft_call(job, snapshot, plan, state, groups[0], level, True)
        return merge_answers([(groups[0], answer)], plan)
    outcomes = scheduler.run_all({
        str(n): partial(_draft_call, job, snapshot, plan, state, group, level, False)
        for n, group in enumerate(groups)})
    failed = [o.error for o in outcomes.values() if not o.ok]
    if len(failed) == len(groups):
        raise failed[0]
    for error in failed:
        diagnostics.validation_failure("resume_draft", [type(error).__name__])
    return merge_answers([(group, outcome.value) for group, outcome
                          in zip(groups, outcomes.values()) if outcome.ok], plan)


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
        if (entity_id not in drafted or len(state["bullets"].get(entity_id, []))
                >= needed(snapshot, entity_id)):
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
        if entity_id not in plan["achievements"] or entity_id in state["achievements"]:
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