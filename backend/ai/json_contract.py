# backend/ai/json_contract.py
"""Strict parsing and schema checking of the JSON an AI provider returns."""
import json
import math
import re

from jsonschema import Draft202012Validator


class ContractError(ValueError):
    """The answer is not valid JSON or does not match its schema.

    `problems` holds paths and rule names only, never the answer's text.
    """

    def __init__(self, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.problems = problems or []


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("Duplicate key in JSON.", ["duplicate_key"])
        result[key] = value
    return result


def _finite(text):
    value = float(text)
    if not math.isfinite(value):
        raise ContractError("Non-finite number in JSON.", ["non_finite_number"])
    return value


def _constant(_):
    raise ContractError("Non-finite number in JSON.", ["non_finite_number"])


_STRING_OR_TRAILING_COMMA = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])')


def _load(text: str):
    return json.loads(
        text,
        object_pairs_hook=_no_duplicates,
        parse_float=_finite,
        parse_constant=_constant,
    )


_OBJECT_LIKE = re.compile(r'\{\s*["}]')


def _closing(text: str, start: int) -> int | None:
    """Find the matching closing brace, ignoring braces inside JSON strings."""
    depth, quoted, escaped = 0, False, False
    for index in range(start, len(text)):
        char = text[index]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if not depth:
                return index
    return None


def _candidate(body: str):
    try:
        return _load(body)
    except json.JSONDecodeError:
        repaired = _STRING_OR_TRAILING_COMMA.sub(lambda match: match.group(1) or "", body)
        if repaired == body:
            raise
        return _load(repaired)


def parse_object(response: str) -> dict:
    """Recover one unambiguous JSON object from code fences or surrounding prose."""
    text = str(response or "")
    found = {}
    start = text.find("{")
    while start != -1:
        end = _closing(text, start)
        object_like = _OBJECT_LIKE.match(text, start)
        following = start + 1
        if end is None:
            if object_like:
                raise ContractError("Invalid JSON: the object is cut off.", ["invalid_json"])
        else:
            try:
                value = _candidate(text[start:end + 1])
                found[json.dumps(value, sort_keys=True)] = value
                following = end + 1
            except (json.JSONDecodeError, RecursionError) as error:
                if object_like:
                    raise ContractError(f"Invalid JSON: {error}", ["invalid_json"]) from error
        start = text.find("{", following)
    if not found:
        raise ContractError("No JSON object in the answer.", ["no_json_object"])
    if len(found) > 1:
        raise ContractError("Several different JSON objects in the answer.",
                            ["ambiguous_json"])
    return next(iter(found.values()))


def validate(data: dict, schema: dict) -> dict:
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=str)
    if errors:
        problems = [
            f"{'/'.join(str(p) for p in error.absolute_path) or '(root)'}: {error.validator}"
            for error in errors[:8]
        ]
        raise ContractError("The answer does not match its schema.", problems)
    return data
