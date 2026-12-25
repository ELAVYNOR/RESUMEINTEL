# backend/generator/artifacts.py
"""Freeze the exact verified files, so preview and download never drift."""
import contextlib
import logging
import shutil
import threading
import uuid

from backend.storage.docstore import user_tag
from backend.storage.paths import generated_root, out_dir
from backend.ai import diagnostics, progress

log = logging.getLogger("resumeai.artifacts")
KEEP = 5
_locks: dict = {}
_guard = threading.Lock()


@contextlib.contextmanager
def user_lock():
    """Wait for the per-user render lock without blocking cancellation."""
    with _guard:
        lock = _locks.setdefault(user_tag(), threading.Lock())
    while not lock.acquire(timeout=0.05):
        progress.check()
    try:
        progress.check()
        yield
    finally:
        lock.release()


def publish(variants: list) -> tuple[str, dict]:
    """Stage exact files, then atomically expose their final artifact directory."""
    artifact_id = uuid.uuid4().hex[:16]
    root = out_dir("artifacts")
    root.mkdir(parents=True, exist_ok=True)
    staging, base = root / f".tmp-{artifact_id}", root / artifact_id
    names = {}
    try:
        staging.mkdir()
        for name in ("css", "assets"):
            source = generated_root() / name
            if source.is_dir():
                shutil.copytree(source, staging / name)
        for variant in variants:
            progress.check()
            for kind in ("html", "pdf"):
                (staging / kind).mkdir(parents=True, exist_ok=True)
                shutil.copy2(variant[kind], staging / kind / variant[kind].name)
            names[variant["name"]] = {kind: variant[kind].name for kind in ("html", "pdf")}
        progress.check()
        staging.rename(base)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    paths = {variant: {kind: base / kind / name for kind, name in entry.items()}
             for variant, entry in names.items()}
    return artifact_id, paths


def _remove(path) -> list[str]:
    """Delete a folder; report error types without disrupting a committed run."""
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        pass
    except OSError as error:
        shutil.rmtree(path, ignore_errors=True)
        return [type(error).__name__]
    return []


def _record(errors: list[str]) -> None:
    if errors:
        log.warning("artifact cleanup incomplete: %s", ",".join(sorted(set(errors))))
        diagnostics.note("artifact_cleanup", {"failed": len(errors),
                                              "types": sorted(set(errors))})


def prune(keep: str = "") -> None:
    """Drop old artifacts after commit, never raising or removing `keep`."""
    errors: list[str] = []
    folders = []
    try:
        for path in out_dir("artifacts").iterdir():
            if path.name.startswith(".") or path.name == keep:
                continue
            try:
                folders.append((path.stat().st_mtime, path))
            except FileNotFoundError:
                continue
            except OSError as error:
                errors.append(type(error).__name__)
    except OSError as error:
        errors.append(type(error).__name__)
    folders.sort(key=lambda item: item[0], reverse=True)
    for _, old in folders[KEEP - 1 if keep else KEEP:]:
        errors += _remove(old)
    _record(errors)


def discard(artifact_id: str) -> None:
    """Remove an artifact that failed verification or was canceled after publish."""
    _record(_remove(out_dir("artifacts") / artifact_id))
