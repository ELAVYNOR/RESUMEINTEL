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


def optimize_prompt(prompt: str) -> Optimization:
    with measure("token_estimation"):
        original = estimate_tokens(prompt)
    if not prompt.startswith("## TRUSTED INSTRUCTIONS\n"):
        return Optimization(prompt, original, original, False)
    candidate = prompt
    if os.getenv("QITO_RESUME_OPTIMIZE", "1").lower() not in {"0", "false", "off"}:
        # Only trusted composer blocks are eligible: JSON evidence and a validated
        # output schema. Free text and repair instructions are never rewritten.
        if prompt.startswith("## TRUSTED INSTRUCTIONS\n"):
            matches = list(_BLOCK.finditer(prompt))
            if len(matches) == 1 and "\n" in matches[0].group(1):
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
                    if compact != raw:
                        candidate = candidate[:start] + compact + "\n" + candidate[end:]
        # Shorten only the exact composer-owned rule, never candidate data.
        if candidate.startswith("## TRUSTED INSTRUCTIONS\n"):
            head, sep, tail = candidate.partition("\n## ")
            head = head.replace(
                "Put concise evidence-linked rationales in the fields that exist for them.",
                "Use brief evidence-linked rationales; no repetition.",
            )
            candidate = head + sep + tail
    if candidate == prompt:
        return Optimization(prompt, original, original, False)
    with measure("token_estimation"):
        count = estimate_tokens(candidate)
    if count >= original:
        return Optimization(prompt, original, original, False)
    return Optimization(candidate, original, count, True)
