# backend/ai/budget.py
"""Generation accounting and cancellation; no cumulative resource budget.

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
        "seconds": float("inf"),
        "calls": float("inf"),
        "tokens": 0,
    }


def remaining_seconds() -> float:
    return float("inf")


def call_timeout(default: float) -> float:
    return default


def exhausted(calls: int = 1) -> str:
    return ""


def available(calls: int = 1) -> bool:
    return True


def reserve(task: str) -> None:
    """Count one call atomically before dispatch."""
    with diagnostics.reservation_lock():
        progress.check()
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
