# backend/ai/progress.py
"""Real pipeline events and cooperative cancellation for one run."""
import contextvars

_sink: contextvars.ContextVar = contextvars.ContextVar("progress_sink", default=None)


class Canceled(BaseException):
    """BaseException, so fallback handlers (except Exception) cannot swallow it."""


def bind(run):
    return _sink.set(run)


def check() -> None:
    run = _sink.get()
    if run is not None and run.cancel.is_set():
        raise Canceled()


def emit(stage: str, state: str = "active", revision: int = 0, message: str = "") -> None:
    check()
    run = _sink.get()
    if run is not None:
        run.add(stage, state, revision, message)


def metric(detail: dict) -> None:
    run = _sink.get()
    if run is not None:
        run.add_metric(detail)


def response_cache():
    return getattr(_sink.get(), "response_cache", None)
