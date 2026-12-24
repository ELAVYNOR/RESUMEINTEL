# backend/generator/artifacts.py
"""Freeze the exact verified files, so preview and download never drift."""
import shutil
import threading
import uuid

from backend.storage.docstore import user_tag
from backend.storage.paths import generated_root, out_dir

KEEP = 5
_locks: dict = {}
_guard = threading.Lock()


def user_lock() -> threading.Lock:
    """Render file names are shared per user, so one render at a time."""
    with _guard:
        return _locks.setdefault(user_tag(), threading.Lock())


def publish(variants: list) -> tuple[str, dict]:
    """(artifact id, {variant: {"html": path, "pdf": path}})."""
    artifact_id = uuid.uuid4().hex[:16]
    base = out_dir("artifacts") / artifact_id
    for name in ("css", "assets"):
        source = generated_root() / name
        if source.is_dir():
            shutil.copytree(source, base / name)
    paths = {}
    for variant in variants:
        entry = {}
        for kind in ("html", "pdf"):
            (base / kind).mkdir(parents=True, exist_ok=True)
            entry[kind] = base / kind / variant[kind].name
            shutil.copy2(variant[kind], entry[kind])
        paths[variant["name"]] = entry
    folders = sorted(base.parent.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in folders[KEEP:]:
        shutil.rmtree(old, ignore_errors=True)
    return artifact_id, paths
