"""Use existing exact and semantic retrieval hints for a conservative first pass."""
import copy
import json

from backend.ai import diagnostics

from .context.tokens import estimate_tokens
from .timing import measure

QUALIFICATION_TYPES = {
    "education", "certification", "certifications", "achievement", "achievements", "experience",
}


def shortlist(data):
    with measure("retrieval"):
        return _shortlist(data)


def _shortlist(data):
    requirements = data.get("requirements", [])
    evidence = data.get("evidence", [])
    hints = data.get("retrieval_hints", {})
    if not requirements or not evidence or not isinstance(hints, dict):
        return None
    ids = {row["id"] for row in evidence}
    selected = set()
    for requirement in requirements:
        matches = hints.get(requirement["id"], [])
        if not matches or not set(matches) <= ids:
            return None
        selected.update(matches)
    selected.update(row["id"] for row in evidence
                    if str(row.get("type", "")).lower() in QUALIFICATION_TYPES)
    if not selected or len(selected) >= len(evidence):
        return None
    result = copy.deepcopy(data)
    result["evidence"] = [row for row in evidence if row["id"] in selected]
    omitted = [row for row in evidence if row["id"] not in selected]
    diagnostics.note("qito_context", {
        "selected": sorted(str(item) for item in selected),
        "omitted": sorted(str(row["id"]) for row in omitted),
        "estimated_saved_tokens": estimate_tokens(
            json.dumps(omitted, ensure_ascii=False, default=str)),
    })
    return result


def complete_direct(answer, data):
    expected = {row["id"] for row in data["requirements"]}
    allowed = {row["id"] for row in data["evidence"]}
    matches = answer.get("matches", [])
    return (
        len(matches) == len(expected)
        and {row["requirement_id"] for row in matches} == expected
        and all(
            row["match_type"] == "direct"
            and row.get("evidence_ids")
            and set(row["evidence_ids"]) <= allowed
            for row in matches
        )
        and not answer.get("gaps")
    )
