"""Shared classification for provider failures.

A request setting is only removed when the provider's error identifies it.
"""
import json
import re
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

_HARD_QUOTA = (
    "insufficient_quota", "insufficient credits", "payment required", "billing_hard_limit",
    "per day", "perday", "requests_per_day",
)
_SOFT_QUOTA = ("quota exceeded", "exceeded your current quota", "billing")
# 520-524 are CDN gateway failures; 529 is an "overloaded" answer.
_TRANSIENT = (408, 425, 500, 502, 503, 504, 520, 521, 522, 523, 524, 529)
_REJECTION = re.compile(
    r"unsupported|not supported|does not support|doesn't support|unknown (parameter|field|name)|"
    r"unrecognized|not permitted|not allowed|extra inputs|cannot be used|not enabled|"
    r"only works in thinking mode|invalid value|is invalid"
)
_PARAMETERS: dict[str, str] = {
    "reasoning": r"\breasoning(\b|[_.]effort)",
    "reasoning_effort": r"reasoning[_ .]?effort",
    "response_format": r"response_format|json_object|json mode",
    "max_tokens": r"\bmax_tokens\b",
    "thinking_config": r"thinking|budget",
    "response_mime_type": r"response_?mime_?type|response mime type|json mode",
}
_TOO_LARGE = (
    "context_length_exceeded", "maximum context length", "context window",
    "request entity too large", "payload too large", "too many tokens", "input token count",
    "prompt is too long",
)
_NO_MODEL = re.compile(
    r"model_not_found|model[^.\n]{0,80}(not found|does not exist)|not a valid model|no endpoints found"
)
_RETRY_DELAY = re.compile(
    r"retry[_ ]?(?:delay|in|after)['\"]?\s*[:=]?\s*['\"]?(\d+(?:\.\d+)?)\s*s"
)


@dataclass(frozen=True)
class Failure:
    kind: str
    retryable: bool = False
    retry_after: float | None = None
    parameter: str | None = None


class ProviderError(RuntimeError):
    def __init__(self, message: str, kind: str = "unknown", status: int | None = None,
                 parameter: str | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.parameter = parameter
        self.retry_after = retry_after


class TruncationError(ProviderError):
    def __init__(self, message: str):
        super().__init__(message, kind="truncation")


def parse_retry_after(value) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(str(value).strip())
    except ValueError:
        try:
            seconds = parsedate_to_datetime(str(value)).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            return None
    if seconds != seconds or seconds in (float("inf"), float("-inf")):
        return None
    return max(0.0, seconds)


def _body(message: str) -> tuple[str, str]:
    try:
        data = json.loads(message)
    except (ValueError, TypeError):
        return message or "", ""
    error = data.get("error", data) if isinstance(data, dict) else data
    if not isinstance(error, dict):
        return str(error), ""
    parts = [error.get(key) for key in ("message", "code", "type", "status")]
    meta = error.get("metadata")
    if isinstance(meta, dict):
        parts.append(meta.get("raw"))
    if error.get("details"):
        parts.append(json.dumps(error["details"]))
    return " ".join(str(part) for part in parts if part is not None), str(error.get("param") or "")


def unsupported_parameter(text: str, param: str, sent) -> str | None:
    if not _REJECTION.search(text.lower()):
        return None
    for name in sorted(sent, key=len, reverse=True):
        pattern = _PARAMETERS[name] if name in _PARAMETERS else re.escape(name)
        if param and (param == name or param.startswith(name + ".")):
            return name
        if not param and re.search(pattern, text, re.I):
            return name
    return None


def classify(status: int | None, message: str = "", headers=None,
             max_wait: float = 60.0, sent=()) -> Failure:
    raw, param = _body(message)
    text = raw.lower()
    header = None
    if headers is not None:
        header = next((value for key, value in headers.items()
                       if str(key).lower() == "retry-after"), None)
    retry_after = parse_retry_after(header)
    if retry_after is None:
        found = _RETRY_DELAY.search((message or "").lower())
        retry_after = float(found.group(1)) if found else None
    long_wait = retry_after is not None and retry_after > max_wait

    if status == 401 or "api_key_invalid" in text or "api key not valid" in text:
        return Failure("authentication")
    if status == 403:
        return Failure("permission")
    if status == 402:
        return Failure("quota")
    if status == 429:
        if any(word in text for word in _HARD_QUOTA) or (
            retry_after is None and any(word in text for word in _SOFT_QUOTA)
        ):
            return Failure("quota", retry_after=retry_after)
        if long_wait:
            return Failure("rate_limit_long", retry_after=retry_after)
        return Failure("rate_limit", True, retry_after)
    if status in _TRANSIENT:
        return Failure("transient", not long_wait, retry_after)
    if status == 413 or (status in (400, 422) and any(word in text for word in _TOO_LARGE)):
        return Failure("payload_too_large")
    if status == 404 or (status in (400, 422) and _NO_MODEL.search(text)):
        return Failure("missing_model")
    if status in (400, 422):
        name = unsupported_parameter(raw, param, sent)
        if name:
            return Failure("unsupported_parameter", parameter=name)
        return Failure("invalid_request")
    return Failure("unknown")


def record_attempt(provider: str, model: str, attempt: int, failure: Failure,
                   status: int | None) -> None:
    """Record a content-free detail for one failed request attempt."""
    from backend.ai import diagnostics, progress
    detail = {
        "provider": provider, "model": model, "attempt": attempt,
        "task": diagnostics.current_task(), "kind_of_failure": failure.kind,
        "status": status, "parameter": failure.parameter,
    }
    diagnostics.note("provider_attempt", detail)
    progress.metric({
        "kind": "retry" if failure.retryable or failure.parameter else "failure",
        **detail,
    })
