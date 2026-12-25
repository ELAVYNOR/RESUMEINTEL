# backend/ai/runs.py
"""In-memory, user-scoped generation runs (one server process)."""
import contextvars
import logging
import threading
import time
import uuid

from fastapi import HTTPException

from backend.ai import progress
from backend.qito.response_cache import ResponseCache

TTL_SECONDS = 1800
MAX_RUNS = 100
DONE = ("optimized", "partial", "fallback", "failed", "canceled")
ENDED = ("done", "failed", "cancelled")

_runs: dict = {}
_lock = threading.Lock()


class Run:
    def __init__(self, owner: str, request_id: str):
        self.id = uuid.uuid4().hex
        self.owner, self.request_id = owner, request_id
        self.status = "queued"
        self.events: list[dict] = []
        self.response_cache = ResponseCache()
        self.qito = {"dispatches": 0, "before": 0, "after": 0, "input": 0, "output": 0,
                     "total": 0, "total_reports": 0, "reasoning": 0, "reasoning_reports": 0,
                     "input_reports": 0, "output_reports": 0, "image_dispatches": 0,
                     "cache_hits": 0, "semantic_passes": 0, "semantic_fallbacks": 0,
                     "retries": 0, "failures": 0,
                     "timings_ms": {}, "timing_counts": {}, "trace": []}
        self.result = self.error = None
        self.cancel = threading.Event()
        self.sealed = False
        self.updated = time.time()
        self._lock = threading.Lock()
        self._tasks: dict = {}

    def add(self, stage, state="active", revision=0, message="", lane=""):
        with self._lock:
            if self.status in DONE:
                return
            task_id = f"{stage}:{revision}" + (f":{lane}" if lane else "")
            attempt, last = self._tasks.get(task_id, (1, None))[:2]
            if last in ENDED:
                if state not in ("queued", "active"):
                    return
                attempt += 1
            elif state == last or (state == "queued" and last == "active"):
                return
            self._event(task_id, attempt, stage, state, revision, message)

    def _event(self, task_id, attempt, stage, state, revision, message):
        self._tasks[task_id] = (attempt, state, stage, revision)
        self.updated = time.time()
        self.events.append({
            "run_id": self.id, "sequence": len(self.events) + 1, "stage": stage,
            "state": state, "revision": revision, "timestamp": self.updated,
            "message": message, "task_id": task_id, "attempt": attempt})

    def add_metric(self, detail):
        with self._lock:
            if self.status in DONE and detail.get("kind") != "usage":
                return
            qito = self.qito
            if detail["kind"] == "timing":
                totals = qito["timings_ms"]
                counts = qito["timing_counts"]
                name = detail["stage"]
                totals[name] = round(totals.get(name, 0.0) + detail["ms"], 3)
                counts[name] = counts.get(name, 0) + 1
                self.updated = time.time()
                return
            if detail["kind"] == "dispatch":
                qito["dispatches"] += 1
                qito["before"] += detail["before"]
                qito["after"] += detail["after"]
                qito["image_dispatches"] += int(detail["image"])
            elif detail["kind"] in {"cache_hit", "semantic_pass", "semantic_fallback"}:
                key = {
                    "cache_hit": "cache_hits",
                    "semantic_pass": "semantic_passes",
                    "semantic_fallback": "semantic_fallbacks",
                }[detail["kind"]]
                qito[key] += 1
            elif detail["kind"] in ("retry", "failure"):
                qito["retries" if detail["kind"] == "retry" else "failures"] += 1
            elif detail["kind"] == "usage":
                for key in ("input", "output", "total", "reasoning"):
                    if detail.get(key) is not None:
                        qito[key] += detail[key]
                        qito[key + "_reports"] += 1
            qito["trace"].append({**detail, "timestamp": time.time()})
            self.updated = time.time()

    def view(self, after: int = 0) -> dict:
        with self._lock:
            return {"run_id": self.id, "status": self.status,
                    "terminal": self.status in DONE,
                    "qito": {k: v.copy() if isinstance(v, (dict, list)) else v
                             for k, v in self.qito.items()},
                    "events": [e for e in self.events if e["sequence"] > after],
                    "result": self.result if self.status in DONE else None,
                    "error": self.error}

    def begin(self) -> bool:
        with self._lock:
            if self.cancel.is_set():
                return False
            self.status = "running"
            return True

    def request_cancel(self) -> None:
        with self._lock:
            if self.status not in DONE and not self.sealed:
                self.cancel.set()
                self.status = "canceling"
                self.updated = time.time()

    def seal(self) -> bool:
        with self._lock:
            if self.cancel.is_set() or self.status in DONE:
                return False
            self.sealed = True
            return True

    def finish(self, status, result=None, error=None):
        with self._lock:
            if self.status in DONE:       # a late result never replaces a final state
                return
            if self.cancel.is_set():
                status, result, error = "canceled", None, None
            if status in ("canceled", "failed"):
                ending = "cancelled" if status == "canceled" else "failed"
                for task_id, (attempt, state, stage, revision) in list(self._tasks.items()):
                    if state not in ENDED:
                        self._event(task_id, attempt, stage, ending, revision, "")
            self.status, self.result, self.error = status, result, error
            self.updated = time.time()


def _clean() -> None:
    now = time.time()
    old = [k for k, r in _runs.items() if r.status in DONE and now - r.updated > TTL_SECONDS]
    finished = sorted((k for k, r in _runs.items() if r.status in DONE),
                      key=lambda k: _runs[k].updated)
    for key in old + finished[:max(0, len(_runs) - MAX_RUNS)]:
        _runs.pop(key, None)


def _work(run: Run, job) -> None:
    progress.bind(run)
    try:
        if not run.begin():
            raise progress.Canceled()
        progress.emit("queued", "done")
        result = job()
        progress.check()
        status = result.get("ai_status") or "optimized"
        run.finish(status if status in DONE else "optimized", result=result)
    except progress.Canceled:
        run.finish("canceled")
    except HTTPException as error:
        run.finish("failed", error={"status": error.status_code, "detail": error.detail})
    except Exception:
        logging.getLogger("resumeai.runs").exception("Run failed")
        run.finish("failed", error={"status": 500, "detail": "Unable to generate resume."})


def start(owner: str, request_id: str, job) -> Run:
    """job() does the work. A repeated request_id returns the same run."""
    with _lock:
        _clean()
        for run in _runs.values():
            if run.owner != owner:
                continue
            if request_id and run.request_id == request_id:
                return run
            if run.status not in DONE:
                raise HTTPException(409, "A resume is already being generated.")
        run = Run(owner, request_id)
        _runs[run.id] = run
    context = contextvars.copy_context()      # user, API keys
    threading.Thread(target=context.run, args=(_work, run, job), daemon=True).start()
    return run


def get(owner: str, run_id: str) -> Run:
    with _lock:
        run = _runs.get(run_id)
    if run is None or run.owner != owner:
        raise HTTPException(404, "Run not found.")
    return run


def cancel(owner: str, run_id: str) -> Run:
    run = get(owner, run_id)
    run.request_cancel()
    return run
