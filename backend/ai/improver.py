# backend/ai/improver.py
"""Stage 5: targeted edits, verified draft selection and the stopping rules."""
import copy
import hashlib
import json
import re
import time
import uuid

from backend.ai import diagnostics
from backend.ai.budget import BudgetExhausted, limits
from backend.ai.contracts import RETRIEVAL_ONLY
from backend.ai.keyword_guard import BANNED_WORDS, has_word, proper_case
from backend.ai.llm import generate_json
from backend.ai.project_rewriter import check_bullets
from backend.ai.resume_writer import _summary_problem, saved_lines
from backend.ai.reviewers import (SCORERS, blockers, composite, entity_ids, known_ids,
                                  review_items, view_of)
from backend.ai.snapshot import names_excluded_project
from backend.ai.summary_generator import fallback_summary
from backend.resume.tailor import headline_problem
from backend.resume.validator import check_draft
from backend.storage import docstore

CALLS_PER_CYCLE = 5          # one revision and four reviews
SCORE_MARGIN = 2.0


def content_hash(draft: dict) -> str:
    keys = ("headline", "summary", "skills", "experience", "projects", "education",
            "certifications", "achievements")
    text = json.dumps([draft[k] if k not in ("experience", "projects")
                       else [r.get("highlights") for r in draft[k]] for k in keys if k in draft],
                      sort_keys=True, default=str)
    return hashlib.sha256(text.casefold().encode("utf-8")).hexdigest()


def actionable(reports: dict, items: list, target: int) -> list[dict]:
    """Findings an edit can fix. Candidate gaps are never sent for rewriting."""
    weak = any(reports[n].score is not None and reports[n].score < target for n in SCORERS)
    editable = {i["item_id"] for i in items} | {i["entity_id"] for i in items if i["entity_id"]}
    editable |= {i["section"] for i in items}
    wanted = ("blocker", "major", "minor") if weak else ("blocker", "major")
    return [{**f.model_dump(), "reviewer": name}
            for name, report in reports.items() for f in report.findings
            if f.category != "candidate_gap" and f.severity in wanted and f.item_id in editable]


def stop_reason(versions: list, cycles: int, started: float) -> str:
    """Why no further improvement should be tried, or "" to continue."""
    limit, latest = limits(), versions[-1]
    reports = latest["reports"]
    if len(versions) > 1 and not better(latest, versions[-2]):
        return "no_improvement"
    scores = [reports[n].score for n in SCORERS if reports[n].score is not None]
    if not scores:
        return "reviews_unavailable"
    if not blockers(reports):
        if len(scores) == len(SCORERS) and min(scores) >= limit["target"]:
            return "targets_met"
    if not actionable(reports, latest["items"], limit["target"]):
        return "no_actionable_findings"
    if cycles >= limit["max_cycles"]:
        return "iteration_budget_exhausted"
    if max(time.monotonic() - started, diagnostics.elapsed_seconds()) > limit["seconds"]:
        return "time_budget_exhausted"
    if diagnostics.calls_made() + CALLS_PER_CYCLE > limit["calls"]:
        return "call_budget_exhausted"
    if limit["tokens"] and diagnostics.tokens_used() >= limit["tokens"]:
        return "token_budget_exhausted"
    return ""


def better(new: dict, old: dict) -> bool:
    """Fewer factual blockers first, then a higher score on the same reviewers."""
    new_blockers, old_blockers = len(blockers(new["reports"])), len(blockers(old["reports"]))
    if new_blockers != old_blockers:
        return new_blockers < old_blockers
    common = {n for n in SCORERS
              if new["reports"][n].score is not None and old["reports"][n].score is not None}
    lost = {n for n in SCORERS if old["reports"][n].score is not None} - common
    if not common or lost:
        return False                    # a draft with missing reviews cannot win
    new_score, old_score = composite(new["reports"], common), composite(old["reports"], common)
    if new_score != old_score:
        return new_score > old_score

    def majors(version):
        return sum(f.severity == "major" and f.category != "candidate_gap"
                   for r in version["reports"].values() for f in r.findings)

    return majors(new) < majors(old)


def revise(version: dict, job, snapshot, analysis: dict):
    """Ask for targeted edits. Returns (new draft or None, record of what happened)."""
    draft, items = version["draft"], version["items"]
    findings = actionable(version["reports"], items, limits()["target"])
    ids = known_ids(draft, items)

    def check(answer):
        entries = answer["patches"] + answer["revision_plan"]
        if any(e["item_id"] not in ids for e in entries):
            from backend.ai.json_contract import ContractError
            raise ContractError("The revision used unknown items.", ["unknown_item_id"])

    data = {**view_of(draft, job, snapshot, items), "findings": findings,
            "skill_pool": snapshot.skill_pool, "budget": snapshot.budget}
    data["findings"] = list({(f["item_id"], f["severity"], f["rationale"], f["action"]): f
                             for f in findings}.values())
    targets = {f["item_id"] for f in findings}
    if not any(target == "skills" or target.startswith("skills.") for target in targets):
        del data["skill_pool"]
    answer = generate_json("draft_revision", data=data, max_output_tokens=4000, check=check)

    allowed = {f["item_id"] for f in findings}
    new, applied, rejected = apply_patches(draft, answer["patches"], items, allowed,
                                           snapshot, analysis)
    record = {"applied": applied, "rejected": rejected,
              "declined": [p["item_id"] for p in answer["revision_plan"]
                           if p["decision"] == "reject"]}
    return new, record


def apply_patches(draft: dict, patches: list, items: list, allowed: set, snapshot,
                  analysis: dict):
    """Apply only verified edits to approved items. Saved facts cannot be patched."""
    new = copy.deepcopy(draft)
    by_id = {i["item_id"]: i for i in items}
    applied, rejected, removals = [], [], []

    def approved(item):
        return bool(allowed & {item["item_id"], item["entity_id"], item["section"]})

    for patch in patches:
        item = by_id.get(patch["item_id"])
        why = ""
        if item is None or not approved(item):
            why = "not an approved item"
        elif patch["op"] == "reorder":
            why = _reorder(new, item, patch, snapshot)
        elif patch["op"] == "remove":
            if ".bullet." not in item["item_id"]:
                why = "only bullets can be removed"
            else:
                removals.append(item)
        else:
            why = _replace(new, item, patch, items, snapshot, analysis)
        if why:
            rejected.append({"item_id": patch["item_id"], "why": why})
        else:
            applied.append({"item_id": patch["item_id"], "op": patch["op"],
                            "reason": patch["reason"]})

    _remove_bullets(new, removals, rejected, applied, snapshot)
    if content_hash(new) == content_hash(draft):
        return None, applied, rejected
    new["parent_id"], new["draft_id"] = draft["draft_id"], uuid.uuid4().hex
    return new, applied, rejected


def _record_of(draft: dict, item: dict, snapshot):
    """Resolve the owning record by saved-record identity, not matching wording."""
    records = draft[item["section"]]
    if item["section"] == "projects":
        ids = [record.get("id") for record in records]
    else:
        kind, drop = (("experience", ("highlights",)) if item["section"] == "experience"
                      else ("achievement", ("description",)))
        ids = entity_ids(records, kind, snapshot, drop)
    return next((record for record, entity_id in zip(records, ids)
                 if entity_id == item["entity_id"]), None)


def _records(draft: dict, item: dict, snapshot):
    """The draft record and bullet number behind a bullet item."""
    number = int(item["item_id"].rsplit(".", 1)[1])
    return _record_of(draft, item, snapshot), number


def _replace(new, item, patch, items, snapshot, analysis) -> str:
    text = " ".join(str(patch.get("text", "")).split())
    ids = patch.get("evidence_ids") or []
    if not text or not ids or not set(ids) <= snapshot.evidence_ids():
        return "missing text or evidence"
    item_id = item["item_id"]
    if item_id == "headline":
        why = headline_problem(text, snapshot, analysis)
        if why:
            return why
        new["headline"] = proper_case(text)
    elif item_id == "summary":
        why = _summary_problem({"text": text, "evidence_ids": ids}, snapshot, analysis)
        if why:
            return why
        new["summary"] = text
    elif ".bullet." in item_id:
        others = [i["text"] for i in items
                  if i["section"] in ("projects", "experience") and i["item_id"] != item_id]
        good, why = check_bullets([{"text": text, "evidence_ids": ids}], item["entity_id"],
                                  snapshot, analysis, 1, others)
        record, number = _records(new, item, snapshot)
        if not good or record is None:
            return "; ".join(why) or "bullet not found"
        record["highlights"][number] = good[0]["text"]
    elif item["section"] == "achievements":
        numbers = [n for n in re.findall(r"\d+", text)
                   if n not in snapshot.text_of(item["entity_id"])]
        if (numbers or not set(ids) <= snapshot.evidence_ids(item["entity_id"])
                or any(has_word(text, w) for w in BANNED_WORDS)):
            return "achievement is not supported"
        record = _record_of(new, item, snapshot)
        if record is None:
            return "achievement not found"
        record["description"] = text
    else:
        return "this line can only be reordered"
    new["claim_evidence"][item_id] = ids
    return ""


def _reorder(new, item, patch, snapshot) -> str:
    if item["section"] != "skills":
        return "only skill lines can be reordered"
    category = item["item_id"].split(".", 1)[1]
    names = list(dict.fromkeys(patch.get("names") or []))
    if not names or not set(names) <= set(snapshot.skill_pool.get(category, [])):
        return "names must come from your saved skills"
    new["skills"][category] = names
    return ""


def _remove_bullets(new, removals, rejected, applied, snapshot) -> None:
    """Remove from the last line up, keeping at least one line, and renumber."""
    claims = new["claim_evidence"]
    for item in sorted(removals, key=lambda i: int(i["item_id"].rsplit(".", 1)[1]), reverse=True):
        record, number = _records(new, item, snapshot)
        if record is None or len(record["highlights"]) < 2:
            rejected.append({"item_id": item["item_id"], "why": "keep at least one line"})
            applied[:] = [a for a in applied if a["item_id"] != item["item_id"]]
            continue
        del record["highlights"][number]
        prefix = f"{item['entity_id']}.bullet."
        for n in range(number, len(record["highlights"]) + 1):
            claims[f"{prefix}{n}"] = claims.get(f"{prefix}{n + 1}", [])
        claims.pop(f"{prefix}{len(record['highlights'])}", None)


def restore_saved(version: dict, snapshot, projects: list, analysis: dict):
    """When no draft passes the fact check: put the saved wording back.

    Returns (draft, items) when the result passes the deterministic checks,
    otherwise None.
    """
    new = copy.deepcopy(version["draft"])
    claims = new["claim_evidence"]
    blocked = {f.item_id for f in blockers(version["reports"])}
    for item in version["items"]:
        item_id = item["item_id"]
        if not blocked & {item_id, item["entity_id"], item["section"]}:
            continue
        if item_id == "headline":
            doc = docstore.read_all_personal().get("profile") or {}
            new["headline"] = str(doc.get("professional_title", ""))
            claims.pop("headline", None)
        elif item_id == "summary":
            doc = docstore.read_all_personal().get("summary") or {}
            saved = str(doc.get("summary", "") if isinstance(doc, dict) else doc).strip()
            if names_excluded_project(saved, snapshot):
                saved = ""
            new["summary"] = saved or fallback_summary(projects)
            claims.pop("summary", None)
        elif ".bullet." in item_id:
            record, number = _records(new, item, snapshot)
            if record is None:
                continue
            used = {t.rstrip(" .").casefold() for t in record["highlights"]}
            lines = saved_lines(snapshot, item["entity_id"])
            cited = [l for l in lines if l[1] in item["evidence_ids"]]
            line = next((l for l in cited + lines if l[0].rstrip(" .").casefold() not in used),
                        None) or (cited or lines)[0]
            record["highlights"][number] = proper_case(line[0].rstrip(" ."))
            claims[item_id] = [line[1]]
        elif item["section"] == "achievements":
            saved = snapshot.entities[item["entity_id"]]["record"].get("description", "")
            record = _record_of(new, item, snapshot)
            if record is not None:
                record["description"] = saved
            claims.pop(item_id, None)
    new["parent_id"], new["draft_id"] = new["draft_id"], uuid.uuid4().hex
    items = review_items(new, snapshot)
    if check_draft(new, items, snapshot, analysis):
        return None
    return new, items


def compare(versions: list, job) -> dict | None:
    """Model comparison and final recommendation. Python still picks and gates."""
    drafts = [{
        "draft_id": v["draft"]["draft_id"],
        "items": [{"item_id": i["item_id"], "text": i["text"]} for i in v["items"]],
        "scores": {n: v["reports"][n].score for n in SCORERS},
        "unresolved": [f.rationale for r in v["reports"].values() for f in r.findings],
    } for v in versions]
    known = {d["draft_id"] for d in drafts}

    def check(answer):
        if answer["preferred_draft_id"] not in known:
            from backend.ai.json_contract import ContractError
            raise ContractError("Unknown draft ID.", ["unknown_draft_id"])

    try:
        return generate_json("draft_decision", data={
            "job": job.model_dump(include={"role", "level", "requirements"},
                                  exclude=RETRIEVAL_ONLY),
            "drafts": drafts, "remaining_budget": {"improvements": 0},
        }, max_output_tokens=2000, check=check)
    except BudgetExhausted:
        raise
    except Exception as error:
        diagnostics.note("decision", {"unavailable": type(error).__name__})
        return None


def select_best(versions: list, preferred: str = "") -> dict | None:
    """Best draft without factual blockers; None when every draft has one."""
    verified = [v for v in versions if not blockers(v["reports"])]
    if not verified:
        return None
    best = verified[0]
    for version in verified[1:]:
        if better(version, best):
            best = version
    for version in verified:                # the model may only break near ties
        if (version["draft"]["draft_id"] == preferred and version is not best
                and composite(version["reports"]) is not None
                and composite(best["reports"]) is not None
                and abs(composite(version["reports"]) - composite(best["reports"])) < SCORE_MARGIN
                and not better(best, version)):
            return version
    return best


def can_break_tie(versions: list) -> bool:
    """Whether model comparison could alter the deterministic winner."""
    best = select_best(versions)
    if best is None or composite(best["reports"]) is None:
        return False
    return any(v is not best and composite(v["reports"]) is not None
               and abs(composite(v["reports"]) - composite(best["reports"])) < SCORE_MARGIN
               and not better(best, v) for v in versions)
