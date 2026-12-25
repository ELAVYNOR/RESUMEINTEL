"""Lossless optimization of ResumeAI's explicitly delimited structured evidence."""
import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache

from .context.tokens import estimate_tokens
from .timing import measure

_BLOCK = re.compile(r"(?m)^<data>\n(.*?)\n</data>$", re.S | re.M)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid(value):
    raise ValueError("nonfinite JSON number")


@lru_cache(maxsize=64)
def _compact_schema(raw: str) -> str:
    """Schemas are static and hold no candidate data, so compact forms are reusable."""
    try:
        schema = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid)
        if isinstance(schema, dict):
            if '"$ref"' not in raw:
                schema = {k: v for k, v in schema.items() if k not in ("$schema", "$id")}
            compact = json.dumps(schema, ensure_ascii=False, separators=(",", ":"),
                                 allow_nan=False)
            if len(compact) < len(raw):
                return compact
    except (ValueError, TypeError, RecursionError):
        pass
    return raw


@dataclass(frozen=True)
class Optimization:
    prompt: str
    original_tokens: int
    optimized_tokens: int
    changed: bool
    strategy: str = "passthrough"
    family: str = ""


_MIN_SAVING = 16
_PADDING = re.compile(r"\n[ \t]*|[:,] ")
_RULE = "Put concise evidence-linked rationales in the fields that exist for them."
_TASK = re.compile(r"\A## TRUSTED INSTRUCTIONS\nTask: (\w+) ")
FAMILIES = {
    "job_intelligence": "analysis", "job_analysis": "analysis",
    "evidence_matching": "matching", "skill_match": "matching", "project_score": "matching",
    "resume_planning": "strategy", "resume_drafting": "drafting",
    "summary": "summary", "title_profile": "title", "project_rewrite": "rewriting",
    "draft_audit": "review", "ats_review": "review", "hr_review": "review",
    "technical_review": "review", "layout_review": "review", "final_review": "review",
    "draft_decision": "review", "draft_revision": "revision",
}
_TEXT_FAMILIES = {"summary", "title"}


def _worth_compacting(block: str) -> bool:
    saving = 0
    for match in _PADDING.finditer(block):
        saving += len(match.group()) if match.group().startswith("\n") else 1
        if saving >= _MIN_SAVING:
            return True
    return False


def _free_text_before(prompt: str, position: int) -> bool:
    """A composer TASK section holds caller text, which is never rewritten."""
    task = prompt.find("\n## TASK\n")
    return task != -1 and task < position


# Descriptive skill sections only; procedures, rules and examples are never removed.
_DESCRIPTIVE = re.compile(r"(?m)^## (?:When to use|Inputs)\n(?:(?!#)[^\n]*\S[^\n]*\n)+\n")


def _drop_repeated_sections(prompt: str) -> str:
    """Send repeated skill descriptions once, without rewriting instructions."""
    start = prompt.find("\n## SKILL\n")
    end = prompt.find("\n## OUTPUT SCHEMA\n")
    if start == -1 or end == -1 or end < start:
        return prompt
    seen: set[str] = set()

    def once(match):
        section = match.group()
        if section in seen:
            return ""
        seen.add(section)
        return section

    return prompt[:start] + _DESCRIPTIVE.sub(once, prompt[start:end]) + prompt[end:]


def optimize_prompt(prompt: str) -> Optimization:
    with measure("token_estimation"):
        original = estimate_tokens(prompt)
    if not prompt.startswith("## TRUSTED INSTRUCTIONS\n"):
        return Optimization(prompt, original, original, False, "passthrough_ordinary")
    found = _TASK.match(prompt)
    family = FAMILIES.get(found.group(1), "other") if found else "other"
    if family in _TEXT_FAMILIES:
        return Optimization(prompt, original, original, False, "passthrough_text", family)
    repair = "\n\n## REJECTED ANSWER\n" in prompt
    multi_skill = family in {"drafting", "review", "revision", "strategy"} and not repair
    candidate = prompt
    if os.getenv("QITO_RESUME_OPTIMIZE", "1").lower() not in {"0", "false", "off"}:
        # Only trusted composer blocks are eligible: JSON evidence and a validated
        # output schema. Free text and repair instructions are never rewritten.
        if prompt.startswith("## TRUSTED INSTRUCTIONS\n"):
            matches = list(_BLOCK.finditer(prompt))
            if (len(matches) == 1 and not _free_text_before(prompt, matches[0].start())
                    and _worth_compacting(matches[0].group(1))):
                match = matches[0]
                try:
                    value = json.loads(
                        match.group(1),
                        object_pairs_hook=_unique,
                        parse_constant=_invalid,
                    )
                    if isinstance(value, dict):
                        compact = json.dumps(
                            value,
                            ensure_ascii=False,
                            separators=(",", ":"),
                            allow_nan=False,
                        ).replace("<", "\\u003c")
                        if json.loads(compact, object_pairs_hook=_unique) == value:
                            candidate = prompt[:match.start(1)] + compact + prompt[match.end(1):]
                except (ValueError, TypeError, RecursionError):
                    pass
        if candidate.startswith("## TRUSTED INSTRUCTIONS\n"):
            marker = "\n## OUTPUT SCHEMA\n"
            if marker in candidate:
                start = candidate.index(marker) + len(marker)
                end = candidate.find("\n## ", start)
                if end != -1:
                    raw = candidate[start:end].strip()
                    compact = _compact_schema(raw)
                    if compact != raw and len(raw) - len(compact) >= _MIN_SAVING:
                        candidate = candidate[:start] + compact + "\n" + candidate[end:]
        if not repair and family == "other":
            head, sep, tail = candidate.partition("\n## ")
            head = head.replace(
                _RULE,
                "Use brief evidence-linked rationales; no repetition.",
            )
            candidate = head + sep + tail
        if multi_skill and (candidate.count("## Inputs\n")
                            + candidate.count("## When to use\n")) > 1:
            candidate = _drop_repeated_sections(candidate)
    if (candidate == prompt
            or len(prompt.encode("utf-8")) - len(candidate.encode("utf-8")) < 3):
        return Optimization(prompt, original, original, False, "passthrough_compact", family)
    with measure("token_estimation"):
        count = estimate_tokens(candidate)
    if count >= original:
        return Optimization(prompt, original, original, False, "passthrough_no_benefit", family)
    return Optimization(candidate, original, count, True,
                        "compacted_repair" if repair else "compacted", family)
