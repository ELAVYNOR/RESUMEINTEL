# backend/ai/budget.py
"""Generation accounting and cancellation; optional hard limits, off by default.

Calls are counted atomically before dispatch.
"""
import os
import time

from backend.ai import diagnostics, progress

MIN_CALL_SECONDS = 5.0


class BudgetExhausted(RuntimeError):
    """A model dispatch could not start inside the request budget."""


def _setting(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, default))))
    except ValueError:
        return default


def limits() -> dict:
    return {
        "max_cycles": _setting("RESUME_MAX_IMPROVEMENTS", 2, 0, 5),
        "target": _setting("RESUME_TARGET_SCORE", 90, 0, 100),
        "seconds": _setting("RESUME_TIME_LIMIT_SECONDS", 0, 0, 3600) or float("inf"),
        "calls": _setting("RESUME_CALL_LIMIT", 0, 0, 200) or float("inf"),
        "tokens": _setting("RESUME_TOKEN_LIMIT", 0, 0, 10_000_000),
    }


def remaining_seconds() -> float:
    return max(0.0, limits()["seconds"] - diagnostics.elapsed_seconds())


def call_timeout(default: float) -> float:
    return min(default, max(MIN_CALL_SECONDS, remaining_seconds()))


def exhausted(calls: int = 1) -> str:
    limit = limits()
    if diagnostics.calls_made() + calls > limit["calls"]:
        return "call_budget_exhausted"
    if remaining_seconds() < MIN_CALL_SECONDS:
        return "time_budget_exhausted"
    if limit["tokens"] and diagnostics.tokens_used() >= limit["tokens"]:
        return "token_budget_exhausted"
    return ""


def available(calls: int = 1) -> bool:
    return not exhausted(calls)


def reserve(task: str) -> None:
    """Count one call atomically before dispatch, or refuse it."""
    with diagnostics.reservation_lock():
        progress.check()
        reason = exhausted(1)
        if reason:
            raise BudgetExhausted(reason)
        diagnostics.attempt()


def retry_sleep(seconds: float) -> None:
    from backend.qito.timing import measure

    end = time.monotonic() + max(0, seconds)
    with measure("retry_wait"):
        while True:
            progress.check()
            delay = end - time.monotonic()
            if delay <= 0:
                return
            time.sleep(min(0.1, delay))
