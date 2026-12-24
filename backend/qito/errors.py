"""Shared classification for provider failures."""
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

_QUOTA_WORDS = (
    "insufficient_quota", "quota exceeded", "exceeded your current quota",
    "billing", "insufficient credits", "payment required",
)
_TRANSIENT = (408, 425, 500, 502, 503, 504)


@dataclass(frozen=True)
class Failure:
    kind: str
    retryable: bool = False
    retry_after: float | None = None


class ProviderError(RuntimeError):
    def __init__(self, message: str, kind: str = "unknown", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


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


def classify(status: int | None, message: str = "", headers=None,
             max_wait: float = 60.0) -> Failure:
    """A long Retry-After denotes a quota window, not a short transient limit."""
    text = (message or "").lower()
    header = None
    if headers is not None:
        header = headers.get("retry-after")
        if header is None:
            header = next(
                (value for key, value in headers.items()
                 if str(key).lower() == "retry-after"),
                None,
            )
    retry_after = parse_retry_after(header)
    if status in (401, 403):
        return Failure("authentication")
    if status == 402:
        return Failure("quota")
    if status == 429:
        if any(word in text for word in _QUOTA_WORDS) or (retry_after or 0) > max_wait:
            return Failure("quota", retry_after=retry_after)
        return Failure("rate_limit", True, retry_after)
    if status in _TRANSIENT:
        usable = retry_after if retry_after is not None and retry_after <= max_wait else None
        return Failure("transient", True, usable)
    if status in (400, 404, 413, 422):
        return Failure("invalid_parameters")
    return Failure("unknown")
