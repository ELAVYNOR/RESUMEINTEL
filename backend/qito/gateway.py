"""API-only execution gateway. Stage 2 optimizes structured evidence losslessly."""
import logging
import time

from .resume_context import optimize_prompt
from .live_trace import scope
from .timing import measure
from . import scheduler

log = logging.getLogger(__name__)


def execute(prompt, *, json_mode=False, max_output_tokens=1200, image=None,
            active_provider, run_provider, supports_vision, is_production,
            providers, budget, diagnostics, progress):
    progress.check()
    with measure("optimization"):
        optimization = optimize_prompt(prompt)
    prompt = optimization.prompt
    primary = active_provider()

    def attempt(name):
        started = time.perf_counter()
        try:
            budget.reserve(diagnostics.current_task())
            note = getattr(diagnostics, "note", None)
            if callable(note):
                note("qito_optimization", {
                    "provider": name,
                    "task": diagnostics.current_task(),
                    "estimated_original_input_tokens": optimization.original_tokens,
                    "estimated_optimized_input_tokens": optimization.optimized_tokens,
                    "changed": optimization.changed,
                    "strategy": optimization.strategy,
                    "family": optimization.family,
                })
            more = {"image": image} if image else {}
            with scope(name, diagnostics.current_task(), optimization, image):
                text = scheduler.abandonable(
                    lambda: run_provider(name, prompt, json_mode, max_output_tokens, **more))
        except Exception as error:
            diagnostics.model_error(name, error)
            raise
        elapsed = time.perf_counter() - started
        diagnostics.call(name, elapsed * 1000, len(prompt), len(text))
        log.info("llm provider=%s %.1fs", name, elapsed)
        progress.check()                  # a late answer of a canceled run is dropped
        return text

    return attempt(primary)
