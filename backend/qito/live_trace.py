"""Request-local tracing; no prompt, image or credential is retained."""
import contextlib
import contextvars

from backend.ai import progress

_current = contextvars.ContextVar("qito_trace", default=None)


@contextlib.contextmanager
def scope(provider, task, optimization, image):
    token = _current.set((provider, task, optimization, bool(image)))
    try:
        yield
    finally:
        _current.reset(token)


def dispatch():
    current = _current.get()
    if current is not None:
        provider, task, optimization, image = current
        progress.metric({
            "kind": "dispatch",
            "provider": provider,
            "task": task,
            "before": optimization.original_tokens,
            "after": optimization.optimized_tokens,
            "image": image,
        })


def usage(provider, input_tokens, output_tokens, *, total=None, reasoning=None, model=None):
    current = _current.get()
    if current is not None:
        input_count = input_tokens if type(input_tokens) is int and input_tokens >= 0 else None
        output_count = output_tokens if type(output_tokens) is int and output_tokens >= 0 else None
        total_count = total if type(total) is int and total >= 0 else None
        if total_count is None and input_count is not None and output_count is not None:
            total_count = input_count + output_count
        reasoning_count = reasoning if type(reasoning) is int and reasoning >= 0 else None
        progress.metric({
            "kind": "usage",
            "task": current[1],
            "model": model,
            "total": total_count,
            "reasoning": reasoning_count,
            "provider": provider,
            "input": input_count,
            "output": output_count,
        })
