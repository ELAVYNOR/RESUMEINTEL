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


def parse_object(response: str) -> dict:
    """Read the one JSON object in an answer (code fences and chatter allowed)."""
    text = str(response or "")
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ContractError("No JSON object in the answer.", ["no_json_object"])
    body = text[start:end + 1]
    try:
        return _load(body)
    except json.JSONDecodeError as error:
        repaired = _STRING_OR_TRAILING_COMMA.sub(lambda match: match.group(1) or "", body)
        if repaired != body:
            try:
                return _load(repaired)
            except json.JSONDecodeError:
                pass
        raise ContractError(f"Invalid JSON: {error.msg}", ["invalid_json"]) from error


def validate(data: dict, schema: dict) -> dict:
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=str)
    if errors:
        problems = [
            f"{'/'.join(str(p) for p in error.absolute_path) or '(root)'}: {error.validator}"
            for error in errors[:8]
        ]
        raise ContractError("The answer does not match its schema.", problems)
    return data
