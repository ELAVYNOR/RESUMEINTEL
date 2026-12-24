from types import SimpleNamespace

import pytest

from backend.ai import budget
from backend.qito.gateway import execute


@pytest.mark.parametrize("provider", ["gemini", "meta", "openrouter"])
def test_no_cross_provider(monkeypatch, provider):
    monkeypatch.setenv("LLM_FALLBACK", "gemini" if provider != "gemini" else "meta")
    calls = []

    def send(name, *args, **kwargs):
        calls.append(name)
        raise RuntimeError("failure")

    noop = lambda *args: None
    with pytest.raises(RuntimeError, match="failure"):
        execute(
            "prompt",
            active_provider=lambda: provider,
            run_provider=send,
            supports_vision=lambda _: True,
            is_production=lambda: False,
            providers=("gemini", "meta", "openrouter"),
            budget=SimpleNamespace(reserve=noop),
            diagnostics=SimpleNamespace(current_task=lambda: "test", model_error=noop),
            progress=SimpleNamespace(check=noop),
        )
    assert calls == [provider]


def test_no_cumulative_budget(monkeypatch):
    monkeypatch.setenv("RESUME_TIME_BUDGET_SECONDS", "1")
    monkeypatch.setenv("RESUME_MAX_MODEL_CALLS", "1")
    assert budget.available(100_000)
    assert budget.call_timeout(60) == 60
    assert budget.remaining_seconds() == float("inf")
