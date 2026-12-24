# backend/ai/llm.py
"""The one way the pipeline talks to a model.

It composes the skill prompt, sends it through analyzer.analyze (Gemini or
Meta, as before), and checks JSON answers against their schema.
"""
import os

from backend.ai import analyzer, diagnostics, progress
from backend.ai.json_contract import ContractError, parse_object, validate
from backend.ai.prompt_composer import compose
from backend.ai.skill_registry import registry
from backend.qito.response_cache import request_key
from backend.qito.timing import measure


def repair_attempts() -> int:
    try:
        value = int(os.getenv("LLM_REPAIR_ATTEMPTS", "1"))
    except ValueError:
        return 1
    return max(0, min(2, value))


def _settings(provider: str) -> tuple:
    """Return configured values that can affect a provider's answer."""
    names = {
        "openrouter": ("OPENROUTER_REASONING_EFFORT", "OPENROUTER_JSON_MODE"),
        "meta": ("META_REASONING_EFFORT", "META_JSON_MODE", "META_API_BASE"),
    }
    return tuple((name, os.getenv(name, "")) for name in names.get(provider, ()))


def generate_text(task_id: str, task_prompt: str, max_output_tokens: int = 1200) -> str:
    with measure("prompt_composition"):
        prompt = compose(task_id, task_prompt)
    with diagnostics.task(task_id):
        return analyzer.analyze(prompt, max_output_tokens=max_output_tokens)


def generate_json(task_id: str, task_prompt: str = "", max_output_tokens: int = 1200,
                  data: dict | None = None, check=None, image: bytes | None = None) -> dict:
    """Return schema-checked data, with a bounded repair call for bad answers.

    data is validated against the task's input schema. check(answer) may raise
    ContractError for rules a schema cannot express, such as unknown IDs.
    """
    task = registry.task(task_id)
    schema = registry.schema(task.schema_id)
    if data is not None and task.input_schema:
        validate(data, registry.schema(task.input_schema))
    with measure("prompt_composition"):
        prompt = compose(task_id, task_prompt, data=data)
    extra = {"image": image} if image else {}

    def checked(answer):
        with measure("validation"):
            validate(answer, schema)
            if check:
                check(answer)
        return answer

    def ask():
        request = prompt
        tokens = max_output_tokens
        with diagnostics.task(task_id):
            for _ in range(repair_attempts() + 1):
                response = analyzer.analyze(request, json_mode=True, max_output_tokens=tokens,
                                            **extra)
                try:
                    with measure("response_parsing"):
                        parsed = parse_object(response)
                    return checked(parsed)
                except ContractError as error:
                    diagnostics.validation_failure(task_id, error.problems)
                    last = error
                    previous = str(response or "").replace("<", "\\u003c")
                    request = (
                        f"{prompt}\n\n## REJECTED ANSWER\nProblems: {'; '.join(error.problems)}\n"
                        f"{previous}\n\n"
                        "Correct only the listed problems. Keep every other fact, wording and ID "
                        "unchanged. Return the complete corrected JSON object only."
                    )
                    tokens = max_output_tokens * 2
        raise ContractError(
            f"The AI returned an invalid {task_id} answer. Please try again.", last.problems
        )

    cache = (
        progress.response_cache()
        if not image and os.getenv("QITO_RESPONSE_CACHE", "1") == "1"
        else None
    )
    if cache is None:
        return ask()

    provider = analyzer.active_provider()
    model = analyzer.provider_status()[provider]["model"]
    key = request_key(prompt, provider, model, max_output_tokens, task=task_id,
                      schema=schema, settings=_settings(provider))
    with measure("cache"):
        cached = cache.get(key)
    if cached is None:
        cached, shared = cache.run_once(key, ask, progress.check)
        if not shared:
            return cached
    progress.check()
    try:
        checked(cached)
    except ContractError:
        cache.invalidate(key)
        return cache.run_once(key, ask, progress.check)[0]
    diagnostics.cache_hit("qito_response")
    progress.metric({"kind": "cache_hit", "provider": provider, "task": task_id})
    return cached
