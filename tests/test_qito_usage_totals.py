from backend.ai import progress
from backend.ai.runs import Run
from backend.qito.live_trace import dispatch, scope, usage
from backend.qito.resume_context import Optimization


def test_totals_reasoning_and_missing_reports():
    run = Run("owner", "request")
    progress.bind(run)
    try:
        with scope("openrouter", "job", Optimization("x", 100, 80, True), None):
            dispatch()
            usage("openrouter", 1208, 8000, total=9208, reasoning=4567, model="future/model")
            dispatch()
            usage("openrouter", 1208, 3000)
            dispatch()
            usage("openrouter", None, None)
        qito = run.view()["qito"]
        assert qito["total"] == 13416
        assert qito["total_reports"] == 2
        assert qito["reasoning"] == 4567
        assert qito["reasoning_reports"] == 1
        assert qito["trace"][1]["model"] == "future/model"
    finally:
        progress.bind(None)
