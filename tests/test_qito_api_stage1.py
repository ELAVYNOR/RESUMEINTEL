from types import SimpleNamespace
import pytest
from backend.qito.gateway import execute
from backend.qito.engine import QitoEngine

@pytest.mark.parametrize("provider", ["gemini", "meta", "openrouter"])
def test_api_gateway(provider, monkeypatch):
    monkeypatch.delenv("LLM_FALLBACK", raising=False)
    calls = []
    def send(name, prompt, json_mode, max_output_tokens, **extra):
        calls.append((name, prompt, json_mode, max_output_tokens, extra))
        return "{}"
    class Exhausted(Exception): pass
    noop = lambda *a: None
    result = execute("exact evidence", json_mode=True, max_output_tokens=321, image=b"png",
        active_provider=lambda: provider, run_provider=send, supports_vision=lambda p: True,
        is_production=lambda: False, providers=("gemini", "meta", "openrouter"),
        budget=SimpleNamespace(reserve=noop, BudgetExhausted=Exhausted),
        diagnostics=SimpleNamespace(current_task=lambda: "test", call=noop, model_error=noop),
        progress=SimpleNamespace(check=noop))
    assert result == "{}"
    assert calls == [(provider, "exact evidence", True, 321, {"image": b"png"})]

def test_original_optimizer_import():
    engine = QitoEngine()
    result = engine.optimize(messages=[{"role":"user", "content":"Write a resume."}], model="test", provider="openrouter")
    assert result.messages[0]["content"] == "Write a resume."
