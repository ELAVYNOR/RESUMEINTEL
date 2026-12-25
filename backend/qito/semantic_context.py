"""Use existing exact and semantic retrieval hints for a conservative first pass."""
import copy
import json
import re

from backend.ai import diagnostics
from backend.ai.keyword_guard import has_word

from .context.tokens import estimate_tokens
from .timing import measure

QUALIFICATION_TYPES = {
    "education", "certification", "certifications", "achievement", "achievements", "experience",
    "profile",
}
_LIMITING = re.compile(
    r"\d|\b(not|never|no|without|only|yet|prototype|coursework|learning|basic|beginner|"
    r"ongoing|pursuing|incomplete|assisted|helped|removed|discontinued)\b", re.I)


def shortlist(data, related=None, neighbours=None):
    """Return a conservative reduced context, or None when evidence is uncertain.

    neighbours(texts) returns the IDs closest in meaning, or raises when the
    search index cannot answer; then the full context is retained.
    """
    with measure("retrieval"):
        return _shortlist(data, related or {}, neighbours)


def _names(requirement):
    return [name for name in [requirement.get("term"), *(requirement.get("aliases") or [])]
            if name]


def _with_siblings(selected, ids, related):
    entities = {related[item][0] for item in selected if item in related}
    return selected | {item for item in ids if item in related and related[item][0] in entities}


def _shortlist(data, related, neighbours):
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
        if not requirement.get("term"):
            kind = str(requirement.get("type", "")).lower()
            if kind and kind not in QUALIFICATION_TYPES:
                return None
            continue
        names = _names(requirement)
        mentioned = {
            row["id"] for row in evidence
            if any(has_word(" ".join([row.get("text", ""),
                                      *related.get(row["id"], ("", []))[1]]), name)
                   for name in names)
        }
        if not mentioned:
            return None
        selected.update(mentioned)
    claims = set(selected)
    selected.update(row["id"] for row in evidence
                    if str(row.get("type", "")).lower() in QUALIFICATION_TYPES
                    or _LIMITING.search(str(row.get("text", ""))))
    selected = _with_siblings(selected, ids, related)
    if neighbours is not None and len(selected) < len(evidence):
        texts = [" ; ".join(_names(r)) or str(r.get("text") or "") for r in requirements]
        texts += [str(row.get("text") or "") for row in evidence if row["id"] in claims]
        try:
            near = set(neighbours([text for text in texts if text.strip()]))
        except Exception as error:
            diagnostics.note("qito_context", {"full_context": type(error).__name__})
            return None
        if not near or not (near & ids):
            return None
        selected = _with_siblings(selected | (near & ids), ids, related)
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
