# backend/resume/validator.py
import json
import re

from backend.ai.keyword_guard import has_word, job_terms

REQUIRED_HEADER = [
    "professional_title",
    "email",
    "phone",
]


def _has_name(header) -> bool:
    if header.get("full_name"):
        return True
    return bool(header.get("first_name") or header.get("last_name"))


def _facts(experience) -> list:
    """Everything saved about each job. Tailored bullets (highlights) and order may differ."""
    return sorted(
        json.dumps({k: v for k, v in item.items() if k != "highlights"},
                   sort_keys=True, default=str)
        for item in experience or []
    )


def validate_resume(resume, source_experience=None):
    """Check the header and that Experience is exactly what was saved."""
    missing = [
        field for field in REQUIRED_HEADER
        if not resume.header.get(field)
    ]
    if not _has_name(resume.header):
        missing = ["full_name", *missing]
    experience_unchanged = (
        True
        if source_experience is None
        else _facts(resume.experience) == _facts(source_experience)
    )
    return {
        "valid": len(missing) == 0 and experience_unchanged,
        "missing": missing,
        "experience_unchanged": experience_unchanged,
    }


# --- Stage 4: deterministic evidence and structure checks on a canonical draft ---
def _finding(item_id: str, rationale: str, action: str, severity: str = "blocker") -> dict:
    return {"severity": severity, "category": "factual", "item_id": item_id,
            "rationale": rationale, "action": action, "evidence_ids": []}


def check_draft(draft: dict, items: list, snapshot, analysis: dict) -> list:
    """items: the draft's claims with their evidence (see reviewers.review_items)."""
    found = []
    records = {e.id: e for e in snapshot.contract.evidence}
    saved = {e.text.rstrip(" .").casefold() for e in records.values()}
    everything = " ".join(e.text + " " + " ".join(e.technologies) for e in records.values())

    for item in items:
        item_id, text = item["item_id"], item["text"]
        if item["section"] == "skills":
            pool = snapshot.skill_pool.get(item_id.split(".", 1)[1], [])
            if any(name not in pool for name in draft["skills"].get(item_id.split(".", 1)[1], [])):
                found.append(_finding(item_id, "Skill is not in your saved skills.", "Remove it."))
            continue
        ids = item["evidence_ids"]
        entity = item.get("entity_id")
        if not ids or not set(ids) <= set(records) or (
                entity and not set(ids) <= snapshot.evidence_ids(entity)):
            found.append(_finding(item_id, "Claim has no valid evidence.", "Use the saved text."))
            continue
        if text.rstrip(" .").casefold() in saved:
            continue
        source = everything
        if entity:
            source = " ".join(e.text + " " + " ".join(e.technologies)
                              for e in snapshot.evidence(entity))
        numbers = [n for n in re.findall(r"\d+", text)
                   if n not in set(re.findall(r"\d+", source))]
        if numbers:
            found.append(_finding(item_id, f"Numbers not in your records: {numbers}",
                                  "Remove the numbers."))
        terms = [t for t in job_terms(analysis, ("skills", "inferred_skills"))
                 if has_word(text, t) and not has_word(source, t)]
        if terms:
            found.append(_finding(item_id, f"Technologies not supported here: {terms}",
                                  "Remove them."))

    for section, kind in (("experience", "experience"), ("education", "education"),
                          ("certifications", "certification")):
        originals = [_without_bullets(snapshot.entities[i]["record"])
                     for i in snapshot.of_type(kind)]
        for record in draft[section]:
            if _without_bullets(record) not in originals:
                found.append(_finding(section, "A saved fact was changed.",
                                      "Restore the saved record."))
    return found


def _without_bullets(record: dict) -> str:
    return json.dumps({k: v for k, v in record.items() if k != "highlights"},
                      sort_keys=True, default=str)
