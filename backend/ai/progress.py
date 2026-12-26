# backend/ai/progress.py
"""Real pipeline events and cooperative cancellation for one run."""
import contextlib
import contextvars

_sink: contextvars.ContextVar = contextvars.ContextVar("progress_sink", default=None)
_lane: contextvars.ContextVar[str] = contextvars.ContextVar("progress_lane", default="")


class Canceled(BaseException):
    """BaseException, so fallback handlers (except Exception) cannot swallow it."""


def bind(run):
    return _sink.set(run)


def check() -> None:
    run = _sink.get()
    if run is not None and run.cancel.is_set():
        raise Canceled()


def cancellable() -> bool:
    return _sink.get() is not None


def seal() -> None:
    """Commit a verified result; later cancellation cannot undo the result."""
    run = _sink.get()
    if run is not None and not run.seal():
        raise Canceled()


def enter_lane(name: str) -> None:
    parent = _lane.get()
    _lane.set(f"{parent}/{name}" if parent else name)


def emit(stage: str, state: str = "active", revision: int = 0, message: str = "") -> None:
    check()
    run = _sink.get()
    if run is not None:
        run.add(stage, state, revision, message, _lane.get())


def metric(detail: dict) -> None:
    run = _sink.get()
    if run is not None:
        run.add_metric({**detail, **({"lane": _lane.get()} if _lane.get() else {})})


def response_cache():
    return getattr(_sink.get(), "response_cache", None) or _direct_cache.get()


_direct_cache: contextvars.ContextVar = contextvars.ContextVar("direct_cache", default=None)


@contextlib.contextmanager
def generation_cache():
    """Use a duplicate-call cache for direct requests outside a managed run."""
    if response_cache() is not None:
        yield
        return
    from backend.qito.response_cache import ResponseCache

    token = _direct_cache.set(ResponseCache())
    try:
        yield
    finally:
        _direct_cache.reset(token)
