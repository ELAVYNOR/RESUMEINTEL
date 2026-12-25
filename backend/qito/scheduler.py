"""Run-aware coordination for parallel work and provider dispatches."""
import contextlib
import contextvars
import hashlib
import os
import threading
import time
import weakref
from collections import deque
from concurrent.futures import Future, wait
from dataclasses import dataclass
from typing import Any, Callable

from backend.ai import progress

_POLL = 0.05


def _max_workers() -> int:
    """A local thread bound sized to this machine. Work is queued, never rejected."""
    try:
        configured = int(os.getenv("QITO_MAX_WORKERS", "0"))
    except ValueError:
        configured = 0
    return configured if configured > 0 else min(256, max(32, 8 * (os.cpu_count() or 1)))


MAX_WORKERS = _max_workers()
_live = 0
_live_lock = threading.Lock()
_background: deque = deque()
_background_live = 0
_local = threading.local()


@dataclass(frozen=True)
class Outcome:
    value: Any = None
    error: Exception | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def _execute(future: Future, context, call) -> None:
    if not future.set_running_or_notify_cancel():
        return
    try:
        future.set_result(context.run(call))
    except BaseException as error:
        future.set_exception(error)


def _spawn(queue: deque) -> bool:
    """Start one helper for a queued job, if the machine bound allows it."""
    global _live
    with _live_lock:
        if _live >= MAX_WORKERS:
            return False
        try:
            first = queue.popleft()
        except IndexError:
            return False
        _live += 1

    def worker():
        global _live
        _local.nested = True
        item = first
        try:
            while True:
                _execute(*item)
                try:
                    item = queue.popleft()
                except IndexError:
                    return
        finally:
            with _live_lock:
                _live -= 1

    try:
        threading.Thread(target=worker, daemon=True, name="qito-worker").start()
    except RuntimeError:
        with _live_lock:
            _live -= 1
        queue.appendleft(first)
        return False
    return True


def _drain() -> None:
    global _background_live
    _local.background = _local.nested = True
    while True:
        with _live_lock:
            if not _background:
                _background_live -= 1
                return
            item = _background.popleft()
        _execute(*item)


def submit(function: Callable) -> Future:
    """Run a leaf operation on the bounded background set; extra work waits its turn."""
    global _background_live
    future = Future()
    item = (future, contextvars.copy_context(), function)
    if getattr(_local, "background", False):
        _execute(*item)
        return future
    with _live_lock:
        _background.append(item)
        start = _background_live < MAX_WORKERS
        if start:
            _background_live += 1
    if start:
        try:
            threading.Thread(target=_drain, daemon=True, name="qito-io").start()
        except RuntimeError:
            with _live_lock:
                _background_live -= 1
                orphaned = not _background_live and item in _background
                if orphaned:
                    _background.remove(item)
            if orphaned:
                _execute(*item)
    return future


def _cancel_queued(queue: deque) -> None:
    while True:
        try:
            future = queue.popleft()[0]
        except IndexError:
            return
        future.cancel()


def join(future: Future):
    """Wait for one future while honoring cancellation in the caller."""
    try:
        while not future.done():
            progress.check()
            wait([future], timeout=_POLL)
        progress.check()
    except BaseException:
        future.cancel()
        raise
    return future.result()


def abandonable(function: Callable):
    """Run provider work where cancellation need not wait for a blocked socket."""
    if not progress.cancellable():
        return function()
    progress.check()
    return join(submit(function))


def run_all(jobs: dict, stages: dict | None = None) -> dict:
    """Run independent jobs concurrently and return one outcome per input key."""
    if not jobs:
        return {}
    progress.check()
    queue: deque = deque()
    futures = {}
    for key, job in jobs.items():
        context = contextvars.copy_context()
        context.run(progress.enter_lane, str(key))
        stage = (stages or {}).get(key)
        if stage:
            context.run(progress.emit, stage, "queued")

        def invoke(job=job, stage=stage):
            try:
                return job()
            except Exception:
                if stage:
                    progress.emit(stage, "failed")
                raise

        futures[key] = Future()
        queue.append((futures[key], context, invoke))

    try:
        waiting = set(futures.values())
        while waiting:
            progress.check()
            while queue and _spawn(queue):
                pass
            item = None
            if queue and (getattr(_local, "nested", False) or not _live):
                with contextlib.suppress(IndexError):
                    item = queue.popleft()
            if item is None:
                _, waiting = wait(waiting, timeout=_POLL)
            else:
                _execute(*item)
                waiting = {future for future in waiting if not future.done()}
        progress.check()
    except BaseException:
        _cancel_queued(queue)
        raise

    outcomes = {}
    for key, future in futures.items():
        try:
            outcomes[key] = Outcome(value=future.result())
        except Exception as error:
            outcomes[key] = Outcome(error=error)
    return outcomes


class _Gate:
    def __init__(self):
        self.condition = threading.Condition()
        self.limit: int | None = None
        self.recover_at = 0
        self.peak = 0
        self.active = 0
        self.waiting = 0
        self.until = 0.0
        self.touched = time.monotonic()

    def idle(self, now: float) -> bool:
        """True when dropping the gate loses no request, cooldown or recent backoff."""
        with self.condition:
            return (not self.active and not self.waiting and now >= self.until
                    and (self.limit is None or now - self.touched > _BACKOFF_MEMORY))

    @contextlib.contextmanager
    def slot(self):
        with self.condition:
            self.waiting += 1
        try:
            while True:
                progress.check()
                with self.condition:
                    now = time.monotonic()
                    if ((self.limit is None or self.active < self.limit)
                            and now >= self.until):
                        self.active += 1
                        self.peak = max(self.peak, self.active)
                        self.touched = now
                        break
                    self.condition.wait(_POLL)
        finally:
            with self.condition:
                self.waiting -= 1
        try:
            yield
        finally:
            with self.condition:
                self.active -= 1
                self.condition.notify_all()

    def throttled(self, retry_after: float | None) -> None:
        with self.condition:
            seen = self.active + 1
            self.recover_at = max(self.recover_at, min(self.peak, seen) or 1)
            self.limit = max(1, seen // 2)
            self.touched = time.monotonic()
            self.until = max(self.until, self.touched + (retry_after or 0.0))

    def succeeded(self) -> None:
        with self.condition:
            if self.limit is not None:
                self.limit += 1
                if self.limit > self.recover_at:
                    self.limit, self.recover_at, self.peak = None, 0, self.active
            self.condition.notify_all()


_REGISTRY_SIZE = 512
_BACKOFF_MEMORY = 600.0
_gates: dict = {}
_retired: "weakref.WeakValueDictionary" = weakref.WeakValueDictionary()
_gates_lock = threading.Lock()


def gate(provider: str, base: str, model: str, api_key: str = "") -> _Gate:
    """One gate per account and model; one user's throttle never slows another."""
    key = (provider, base, model, hashlib.sha256(api_key.encode()).hexdigest()[:16])
    with _gates_lock:
        found = _gates.get(key)
        if found is None:
            if len(_gates) >= _REGISTRY_SIZE:
                now = time.monotonic()
                for old in [k for k, item in _gates.items() if item.idle(now)]:
                    _retired[old] = _gates.pop(old)
            found = _gates[key] = _retired.pop(key, None) or _Gate()
        return found


def reset() -> None:
    with _gates_lock:
        _gates.clear()
        _retired.clear()
