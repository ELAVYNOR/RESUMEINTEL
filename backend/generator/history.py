"""Per-user log of generated resumes (feeds the dashboard)."""
import json
import re
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from backend.generator.artifacts import discard
from backend.storage.paths import generated_root

LIMIT = 100
lock = threading.Lock()
router = APIRouter(prefix="/generate/history", tags=["History"])


def stamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def seed() -> list:
    root = generated_root() / "artifacts"
    if not root.is_dir():
        return []
    folders = [path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")]
    folders.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return [
        {"id": path.name, "title": "General", "created": stamp(path.stat().st_mtime)}
        for path in folders
    ]


def load() -> list:
    try:
        return json.loads((generated_root() / "history.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return seed()
    except (OSError, ValueError):
        return []


def save(items: list) -> None:
    root = generated_root()
    root.mkdir(parents=True, exist_ok=True)
    temporary = root / ".history.tmp"
    try:
        temporary.write_text(json.dumps(items[:LIMIT]), encoding="utf-8")
        temporary.replace(root / "history.json")
    finally:
        temporary.unlink(missing_ok=True)


def record(artifact_id: str, title: str) -> None:
    with lock:
        items = [item for item in load() if item.get("id") != artifact_id]
        now = datetime.now(timezone.utc).isoformat()
        save([{"id": artifact_id, "title": title or "General", "created": now}] + items)


@router.get("")
def list_history():
    result = []
    for item in load():
        base = generated_root() / "artifacts" / item["id"]
        urls = {}
        for kind in ("html", "pdf"):
            name = f"resume.{kind}"
            exists = (base / kind / name).is_file()
            urls[kind] = f"/generated/artifacts/{item['id']}/{kind}/{name}" if exists else None
        result.append({**item, **urls})
    return result


@router.delete("/{artifact_id}")
def delete_history(artifact_id: str):
    if not re.fullmatch(r"[0-9a-f]{16}", artifact_id):
        raise HTTPException(status_code=404, detail="Not found")
    with lock:
        save([item for item in load() if item.get("id") != artifact_id])
        discard(artifact_id)
    return {"deleted": artifact_id}
