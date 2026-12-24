"""Monotonic stage timings for one run; only names and durations are retained."""
import contextlib
import time

from backend.ai import diagnostics, progress


def record(stage: str, ms: float) -> None:
    diagnostics.timing(stage, ms)
    progress.metric({"kind": "timing", "stage": stage, "ms": ms})


@contextlib.contextmanager
def measure(stage: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        record(stage, (time.perf_counter() - started) * 1000)
