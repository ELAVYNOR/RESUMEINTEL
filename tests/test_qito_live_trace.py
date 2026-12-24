from types import SimpleNamespace

from backend.ai import progress
from backend.ai.runs import Run
from backend.qito.live_trace import dispatch, scope, usage
from backend.qito.resume_context import Optimization
from backend.qito.gateway import execute


def test_trace_retries_and_missing_usage():
    run = Run("owner", "request")
    progress.bind(run)
    try:
        with scope("meta", "review", Optimization("x", 100, 80, True), None):
            dispatch()
            dispatch()
            usage("meta", 85, None)
        qito = run.view()["qito"]
        assert (qito["dispatches"], qito["before"], qito["after"]) == (2, 200, 160)
        assert (qito["input"], qito["input_reports"], qito["output_reports"]) == (85, 1, 0)
        assert len(qito["trace"]) == 3
    finally:
        progress.bind(None)


def test_gateway_scopes_provider_dispatch_and_usage():
    run = Run("owner", "request")
    progress.bind(run)
    try:
        def send(provider, prompt, json_mode, max_output_tokens, **extra):
            dispatch()
            usage(provider, 19, None)
            return "answer"

        noop = lambda *args: None
        result = execute(
            "plain prompt",
            active_provider=lambda: "meta",
            run_provider=send,
            supports_vision=lambda _: True,
            is_production=lambda: True,
            providers=("meta",),
            budget=SimpleNamespace(
                reserve=noop,
                BudgetExhausted=type("BudgetExhausted", (Exception,), {}),
            ),
            diagnostics=SimpleNamespace(
                current_task=lambda: "analysis",
                call=noop,
                model_error=noop,
            ),
            progress=progress,
        )

        qito = run.view()["qito"]
        assert result == "answer"
        assert (qito["dispatches"], qito["before"], qito["after"]) == (1, 4, 4)
        assert (qito["input"], qito["input_reports"], qito["output_reports"]) == (19, 1, 0)
    finally:
        progress.bind(None)
