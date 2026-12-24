import pytest

from backend.ai import budget, diagnostics


def test_call_reservations_are_counted_without_a_cumulative_limit(monkeypatch):
    monkeypatch.setenv("RESUME_MAX_MODEL_CALLS", "8")
    with diagnostics.run():
        for _ in range(12):
            budget.reserve("resume_drafting")
        assert diagnostics.calls_made() == 12
        assert budget.available(100_000)
        assert budget.exhausted() == ""


def test_timeout_is_not_clamped_to_a_cumulative_deadline():
    with diagnostics.run() as run:
        run["started_monotonic"] -= 10_000
        assert budget.call_timeout(120) == 120
        assert budget.remaining_seconds() == float("inf")
