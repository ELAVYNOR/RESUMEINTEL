# backend/ai/diagnostics.py
"""What happened during one generation: calls, cache, fallbacks, timings, tokens.

Only names, counts and durations are kept. Prompts, answers, keys and
candidate data are never stored or logged here.
"""
import contextlib
import contextvars
import copy
import logging
import threading
import time
import uuid

log = logging.getLogger("resumeai.diagnostics")

SCHEMA_VERSION = "1.0"

_run: contextvars.ContextVar[dict | None] = contextvars.ContextVar("diag_run", default=None)
_task: contextvars.ContextVar[str] = contextvars.ContextVar("diag_task", default="other")
_last_status: contextvars.ContextVar[str] = contextvars.ContextVar("diag_last", default="none")
_lock = threading.Lock()
_reservations = threading.RLock()


def _empty() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "started_monotonic": time.monotonic(),
        "run_id": uuid.uuid4().hex,
        "status": "optimized",
        "cache_hits": [],
        "llm_calls": [],
        "usage": [],
        "model_errors": [],
        "validation_failures": [],
        "fallbacks": [],
        "overrides": [],
        "stages_ms": {},
        "pdf": [],
    }


@contextlib.contextmanager
def run():
    """Start collecting, or join the run that is already collecting."""
    current = _run.get()
    if current is not None:
        yield current
        return
    current = _empty()
    token = _run.set(current)
    try:
        yield current
    finally:
        _last_status.set(current["status"])
        log.info(
            "run=%s status=%s calls=%d cache_hits=%d fallbacks=%d validation_failures=%d",
            current["run_id"], current["status"], len(current["llm_calls"]),
            len(current["cache_hits"]), len(current["fallbacks"]),
            len(current["validation_failures"]),
        )
        _run.reset(token)


@contextlib.contextmanager
def task(name: str):
    token = _task.set(name)
    try:
        yield
    finally:
        _task.reset(token)


def current_task() -> str:
    return _task.get()


def _add(key: str, item) -> None:
    current = _run.get()
    if current is not None:
        with _lock:
            current[key].append(item)


def call(provider: str, ms: float, prompt_chars: int, response_chars: int) -> None:
    _add("llm_calls", {"task": _task.get(), "provider": provider, "ms": round(ms, 1),
                       "prompt_chars": prompt_chars, "response_chars": response_chars})


def usage(provider: str, input_tokens, output_tokens, **details) -> None:
    """Token counts as reported by the provider."""
    input_count = input_tokens if type(input_tokens) is int and input_tokens >= 0 else None
    output_count = output_tokens if type(output_tokens) is int and output_tokens >= 0 else None
    total = details.get("total")
    if type(total) is not int or total < 0:
        total = input_count + output_count if input_count is not None and output_count is not None else None
    reasoning = details.get("reasoning")
    if type(reasoning) is not int or reasoning < 0:
        reasoning = None
    model = details.get("model")
    if not isinstance(model, str):
        model = None
    from backend.qito.live_trace import usage as trace_usage
    trace_usage(provider, input_count, output_count, total=total, reasoning=reasoning, model=model)
    current = _run.get()
    log.info("tokens run=%s task=%s provider=%s in=%s out=%s",
             current["run_id"] if current else "-", _task.get(), provider,
             input_count, output_count)
    _add("usage", {"task": _task.get(), "provider": provider,
                   "input": input_count, "output": output_count,
                   "total": total, "reasoning": reasoning, "model": model})


def chat_usage(provider: str, data, *, required: bool = False) -> None:
    """Record an OpenAI-style usage object without trusting its shape or counts."""
    body = data if isinstance(data, dict) else {}
    found = body.get("usage")
    if required and not isinstance(found, dict):
        return
    found = found if isinstance(found, dict) else {}
    details = found.get("completion_tokens_details")
    details = details if isinstance(details, dict) else {}
    usage(provider, found.get("prompt_tokens"), found.get("completion_tokens"),
          total=found.get("total_tokens"), reasoning=details.get("reasoning_tokens"),
          model=body.get("model"))


def timing(stage_name: str, ms: float) -> None:
    """Summed task durations; parallel work may exceed elapsed wall-clock time."""
    current = _run.get()
    if current is not None:
        with _lock:
            table = current.setdefault("timings_ms", {})
            table[stage_name] = round(table.get(stage_name, 0.0) + ms, 3)


def model_error(provider: str, error: Exception) -> None:
    log.warning("model error task=%s provider=%s type=%s",
                _task.get(), provider, type(error).__name__)
    _add("model_errors", {"task": _task.get(), "provider": provider,
                          "type": type(error).__name__,
                          "kind": getattr(error, "kind", "unknown")})


def validation_failure(stage: str, problems: list[str]) -> None:
    log.warning("validation failed stage=%s problems=%d", stage, len(problems))
    parse = {"invalid_json", "no_json_object", "duplicate_key", "non_finite_number"}
    kind = "invalid_json" if parse & set(problems) else "validation"
    _add("validation_failures", {"stage": stage, "problems": list(problems), "kind": kind})


def fallback(stage: str, reason: str) -> None:
    """Label output that did not come from a successful AI step."""
    log.warning("fallback stage=%s reason=%s", stage, reason)
    _add("fallbacks", {"stage": stage, "reason": reason})
    current = _run.get()
    if current is not None:
        current["status"] = "fallback"


def partial(stage: str, reason: str) -> None:
    """An optional step did not finish; the result is incomplete, not replaced."""
    log.warning("partial stage=%s reason=%s", stage, reason)
    _add("fallbacks", {"stage": stage, "reason": reason})
    current = _run.get()
    if current is not None and current["status"] == "optimized":
        current["status"] = "partial"


def elapsed_seconds() -> float:
    current = _run.get()
    return time.monotonic() - current["started_monotonic"] if current else 0.0


def reservation_lock():
    return _reservations


def attempt() -> None:
    """One dispatched request, including retries and failed calls."""
    current = _run.get()
    if current is not None:
        with _lock:
            current["attempts"] = current.get("attempts", 0) + 1


def calls_made() -> int:
    current = _run.get()
    if not current:
        return 0
    return max(len(current["llm_calls"]), current.get("attempts", 0))


def tokens_used() -> int:
    current = _run.get()
    items = current["usage"] if current else []
    # Some providers report thinking tokens only in the total.
    return sum(max(u.get("total") or 0, (u.get("input") or 0) + (u.get("output") or 0))
               for u in items)


def cache_hit(cache: str) -> None:
    log.info("cache hit: %s", cache)
    _add("cache_hits", cache)


def override(field: str, reason: str) -> None:
    """The builder replaced or kept a value instead of AI output."""
    _add("overrides", {"field": field, "reason": reason})


def note(kind: str, detail: dict) -> None:
    """Ranking rationale and retrieval counts (IDs and numbers only)."""
    current = _run.get()
    if current is not None:
        with _lock:
            current.setdefault("notes", []).append({"kind": kind, **detail})


def run_id() -> str:
    current = _run.get()
    return current["run_id"] if current else uuid.uuid4().hex


def stage(name: str, ms: float) -> None:
    current = _run.get()
    if current is not None:
        with _lock:
            current["stages_ms"][name] = round(ms, 1)


def pdf(name: str, trimmed_items: int, zoom: float) -> None:
    _add("pdf", {"file": name, "trimmed_items": trimmed_items, "zoom": zoom})


def fallback_count() -> int:
    current = _run.get()
    return len(current["fallbacks"]) if current else 0


def snapshot() -> dict | None:
    current = _run.get()
    with _lock:
        return copy.deepcopy(current)


def last_status() -> str:
    return _last_status.get()
