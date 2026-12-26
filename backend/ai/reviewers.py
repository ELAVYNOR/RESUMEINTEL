# backend/ai/reviewers.py
"""Stage 4: evidence audit and independent ATS, HR and technical reviews.

Each reviewer gets the same draft, job analysis and evidence. None of them sees
another review or the writer's own opinion. Python calculates every total.
"""
import hashlib
import json
from functools import partial

from backend.ai import diagnostics, progress
from backend.ai.budget import BudgetExhausted
from backend.ai.ats_score import RUBRIC_VERSION, weighted_score
from backend.ai.contracts import RETRIEVAL_ONLY, Finding, ReviewReport
from backend.ai.json_contract import ContractError
from backend.ai.keyword_guard import has_word
from backend.ai.llm import generate_json
from backend.qito import scheduler
from backend.ai.matcher import MATCH_STRENGTH, names_of
from backend.resume.recruiter_check import presentation_findings
from backend.resume.validator import check_draft

SCORERS = {"ats": "ats_review", "hr": "hr_review", "technical": "technical_review"}
SECTIONS = ("headline", "summary", "skills", "projects", "experience", "education",
            "certifications", "achievements")


def _facts(record: dict, drop: tuple) -> str:
    return json.dumps({k: v for k, v in record.items() if k not in drop},
                      sort_keys=True, default=str)


def entity_ids(records: list, kind: str, snapshot, drop: tuple) -> list:
    """The snapshot ID behind each draft record (saved records carry no ID)."""
    free = {i: _facts(snapshot.entities[i]["record"], drop) for i in snapshot.of_type(kind)}
    result = []
    for record in records:
        found = next((i for i, facts in free.items() if facts == _facts(record, drop)), None)
        free.pop(found, None)
        result.append(found)
    return result


def review_items(draft: dict, snapshot) -> list[dict]:
    """Every editable statement of the draft, with the evidence it cites."""
    claims = draft["claim_evidence"]
    items = []

    def add(item_id, section, text, evidence_ids, entity_id=None, label=""):
        items.append({"item_id": item_id, "section": section, "text": text,
                      "evidence_ids": evidence_ids, "entity_id": entity_id,
                      "label": label or section.title()})

    if "headline" in claims:
        add("headline", "headline", draft["headline"], claims["headline"])
    saved_summary = claims.get("summary")
    if saved_summary:
        add("summary", "summary", draft["summary"], saved_summary)

    groups = (
        ("projects", [p.get("id") for p in draft["projects"]]),
        ("experience", entity_ids(draft["experience"], "experience", snapshot, ("highlights",))),
    )
    for section, ids in groups:
        for record, entity_id in zip(draft[section], ids):
            name = record.get("title") or record.get("position") or record.get("company") or ""
            for n, text in enumerate(record.get("highlights") or []):
                key = f"{entity_id}.bullet.{n}"
                if key in claims:
                    add(key, section, text, claims[key], entity_id,
                        f"{section.title()} '{name}' line {n + 1}")

    ids = entity_ids(draft["achievements"], "achievement", snapshot, ("description",))
    for record, entity_id in zip(draft["achievements"], ids):
        key = f"{entity_id}.description"
        if key in claims:
            add(key, "achievements", record.get("description", ""), claims[key], entity_id,
                f"Achievement '{record.get('title', '')}'")

    for category, names in draft["skills"].items():
        add(f"skills.{category}", "skills", ", ".join(names),
            sorted(snapshot.evidence_ids(f"skill-{category}")), None, f"Skills: {category}")
    return items


def view_of(draft: dict, job, snapshot, items: list) -> dict:
    """What reviewers see. No name, contact details, photo or links."""
    wanted = ("position", "role", "company", "start_date", "end_date", "degree",
              "specialization", "college", "cgpa", "title", "issuer", "issue_date",
              "technologies", "display_technologies", "date")

    def facts(records):
        return [{k: r[k] for k in wanted if r.get(k)} for r in records]

    return {
        "job": job.model_dump(include={"role", "level", "domain", "requirements",
                                       "responsibilities"}, exclude=RETRIEVAL_ONLY),
        "items": [{k: i[k] for k in ("item_id", "section", "text", "evidence_ids")}
                  for i in items],
        "records": {name: facts(draft[name]) for name in
                    ("projects", "experience", "education", "certifications", "achievements")},
        "evidence": [{"id": e.id, "text": e.text} for e in snapshot.contract.evidence],
        "profile_type": snapshot.contract.profile_type,
    }


def known_ids(draft: dict, items: list) -> set:
    return ({i["item_id"] for i in items} | {i["entity_id"] for i in items if i["entity_id"]}
            | set(SECTIONS) | {p.get("id") for p in draft["projects"]})


def draft_text(draft: dict) -> str:
    parts = [draft["headline"], draft["summary"]]
    for names in draft["skills"].values():
        parts += names
    for record in draft["projects"] + draft["experience"]:
        parts += record.get("highlights") or []
        parts += record.get("technologies") or []
        parts.append(str(record.get("title") or record.get("position") or ""))
    for record in draft["education"] + draft["certifications"] + draft["achievements"]:
        parts += [str(v) for v in record.values() if isinstance(v, str)]
    return " ".join(parts)


def requirement_coverage(job, report, draft: dict):
    """Coverage of requirements by what the resume actually says."""
    text = draft_text(draft)
    matches = {m.requirement_id: m for m in report.matches}
    scores, findings = {}, []
    for priority in ("mandatory", "preferred"):
        group = [r for r in job.requirements if r.priority == priority]
        if not group:
            continue
        got = 0.0
        for requirement in group:
            match = matches[requirement.id]
            shown = not requirement.term or any(has_word(text, n) for n in names_of(requirement))
            if match.match_type == "unknown":
                findings.append({
                    "severity": "major" if priority == "mandatory" else "minor",
                    "category": "candidate_gap", "item_id": "skills",
                    "rationale": f"No saved evidence for: {requirement.text}",
                    "action": "Add it to your records only if you really have it."})
                continue
            got += MATCH_STRENGTH[match.match_type] if shown or match.match_type != "direct" else 0
            if match.match_type == "direct" and not shown:
                findings.append({
                    "severity": "major", "category": "presentation", "item_id": "skills",
                    "rationale": f"You have this but the resume does not show it: {requirement.text}",
                    "action": "Mention it where your evidence supports it."})
        scores[f"{priority}_coverage"] = round(100 * got / len(group), 1)
    return scores, findings


def _checker(ids: set, evidence: set):
    def check(answer):
        problems = []
        for item in answer.get("findings", []) + answer.get("claims", []):
            if item["item_id"] not in ids:
                problems.append("unknown_item_id")
            if not set(item.get("evidence_ids") or []) <= evidence:
                problems.append("unknown_evidence_id")
        if problems:
            raise ContractError("The review used unknown IDs.", sorted(set(problems)))

    return check


def _report(name, draft, status, findings=(), **more) -> ReviewReport:
    return ReviewReport(
        run_id=diagnostics.run_id(), provenance=f"review:{name}", status=status,
        reviewer=name, rubric_version=RUBRIC_VERSION, draft_id=draft["draft_id"],
        findings=[Finding(**{k: v for k, v in f.items() if k in Finding.model_fields})
                  for f in findings], **more)


def _ask(task: str, data: dict, check):
    progress.emit(task)
    try:
        answer = generate_json(task, data=data, max_output_tokens=3500, check=check)
    except BudgetExhausted:
        raise
    except Exception as error:      # an outage must be visible, never a made-up score
        diagnostics.partial(task, f"review unavailable ({type(error).__name__})")
        progress.emit(task, "failed")
        return None
    progress.emit(task, "done")
    return answer


def evidence_hash(snapshot) -> str:
    """Identify everything about the evidence that a review was made against."""
    contract = snapshot.contract
    records = sorted(
        (e.model_dump(mode="json") if hasattr(e, "model_dump") else dict(vars(e))
         for e in contract.evidence), key=lambda row: str(row["id"]))
    scope = {name: getattr(contract, name, None)
             for name in ("user_scope", "profile_type", "preferences")}
    return hashlib.sha256(json.dumps(
        [records, scope], ensure_ascii=False, sort_keys=True, default=str
    ).encode("utf-8")).hexdigest()


def review_draft(draft: dict, job, report, snapshot, analysis: dict) -> dict:
    """{"evidence": ..., "ats": ..., "hr": ..., "technical": ...} for this draft."""
    items = review_items(draft, snapshot)
    fixed = check_draft(draft, items, snapshot, analysis)       # deterministic first
    wording = presentation_findings(items, analysis)
    coverage, coverage_findings = requirement_coverage(job, report, draft)
    data = view_of(draft, job, snapshot, items)
    check = _checker(known_ids(draft, items), snapshot.evidence_ids())

    tasks = {"evidence": "draft_audit", **SCORERS}
    outcomes = scheduler.run_all(
        {name: partial(_ask, task, data, check) for name, task in tasks.items()},
        stages=tasks)
    for name, outcome in outcomes.items():
        if not outcome.ok:
            diagnostics.partial(tasks[name],
                                f"review unavailable ({type(outcome.error).__name__})")
            progress.emit(tasks[name], "failed")
    answers = {name: outcome.value for name, outcome in outcomes.items()}

    audit = answers["evidence"]
    text_of = {i["item_id"]: i["text"].rstrip(" .").casefold() for i in items}
    saved = {e.text.rstrip(" .").casefold() for e in snapshot.contract.evidence}
    findings = list(fixed) + wording
    for claim in (audit or {}).get("claims", []):
        verdict = claim["verdict"]
        # Skill lines are checked exactly against your saved skills by Python.
        if (verdict in ("supported", "paraphrase") or claim["item_id"].startswith("skills")
                or text_of.get(claim["item_id"]) in saved):
            continue
        findings.append({
            "severity": "major" if verdict == "uncertain" else "blocker",
            "category": "factual", "item_id": claim["item_id"], "rationale": claim["rationale"],
            "action": claim.get("correction") or "Use the saved wording.",
            "evidence_ids": claim.get("evidence_ids", [])})
    findings += [{**f, "severity": "major" if f["severity"] == "blocker" else f["severity"]}
                 for f in (audit or {}).get("findings", [])]
    reports = {"evidence": _report("evidence", draft,
                                   "optimized" if audit else "failed", findings)}

    absent = set()
    if not draft["experience"]:
        absent.add("experience")
    if not draft["projects"]:
        absent.add("projects")
    absent |= {f"{p}_coverage" for p in ("mandatory", "preferred") if f"{p}_coverage" not in coverage}

    for name in SCORERS:
        answer = answers[name]
        extra = coverage_findings if name == "ats" else []
        if answer is None:
            reports[name] = _report(name, draft, "failed", extra)
            continue
        dimensions = dict(answer["dimensions"])
        if name == "ats":
            dimensions.update(coverage)          # coverage is calculated, not judged
        score, used = weighted_score(dimensions, name, absent)
        theirs = [{**f, "severity": "major" if f["severity"] == "blocker" else f["severity"]}
                  for f in answer["findings"]]
        if score is None:
            diagnostics.partial(SCORERS[name], "review incomplete: dimension missing")
        reports[name] = _report(
            name, draft, "optimized" if score is not None else "partial", theirs + extra,
            score=score, dimension_scores=used, strengths=answer.get("strengths", []),
            verdict=answer.get("verdict", ""))
    bound = evidence_hash(snapshot)
    for item in reports.values():
        item.evidence_hash = bound
    return reports


def blockers(reports: dict) -> list[Finding]:
    return [f for r in reports.values() for f in r.findings if f.severity == "blocker"]


def composite(reports: dict, only: set | None = None):
    scores = [reports[n].score for n in SCORERS
              if reports[n].score is not None and (only is None or n in only)]
    return round(sum(scores) / len(scores), 1) if scores else None
