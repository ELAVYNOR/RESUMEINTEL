"""Per-user library of generated resumes. Entries stay until the user deletes them."""
import json
import re
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from pydantic import BaseModel, Field

from backend.generator.artifacts import discard
from backend.storage.paths import generated_root

VARIANTS = {"resume": "", "resume_photo": "photo_"}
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
        temporary.write_text(json.dumps(items), encoding="utf-8")
        temporary.replace(root / "history.json")
    finally:
        temporary.unlink(missing_ok=True)


def record(artifact_id: str, title: str, *, mode: str = "", profile_type: str = "",
           skills: list | None = None) -> None:
    with lock:
        items = [item for item in load() if item.get("id") != artifact_id]
        now = datetime.now(timezone.utc).isoformat()
        save([{"id": artifact_id, "title": title or "General", "created": now,
               "mode": mode, "profile_type": profile_type,
               "skills": list(skills or [])[:4]}] + items)


def check_id(artifact_id: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{16}", artifact_id):
        raise HTTPException(status_code=404, detail="Not found")


@router.get("")
def list_history():
    result = []
    for item in load():
        base = generated_root() / "artifacts" / item["id"]
        urls = {}
        for variant, prefix in VARIANTS.items():
            for kind in ("html", "pdf"):
                name = f"{variant}.{kind}"
                exists = (base / kind / name).is_file()
                urls[prefix + kind] = (
                    f"/generated/artifacts/{item['id']}/{kind}/{name}" if exists else None)
        result.append({**item, **urls})
    return result


class Rename(BaseModel):
    title: str = Field(..., min_length=1, max_length=80)
    variant: str = "resume"


@router.patch("/{artifact_id}")
def rename_history(artifact_id: str, data: Rename):
    check_id(artifact_id)
    title = data.title.strip()
    if not title or data.variant not in VARIANTS:
        raise HTTPException(status_code=422, detail="Enter a title.")
    with lock:
        items = load()
        entry = next((item for item in items if item.get("id") == artifact_id), None)
        if entry is None:
            raise HTTPException(status_code=404, detail="Not found")
        entry["names"] = {**entry.get("names", {}), data.variant: title}
        save(items)
    return {"renamed": artifact_id}


@router.delete("/{artifact_id}")
def delete_history(artifact_id: str, variant: str | None = None):
    """Delete one version (with or without photo), or the whole generation."""
    check_id(artifact_id)
    if variant is not None and variant not in VARIANTS:
        raise HTTPException(status_code=404, detail="Not found")
    with lock:
        items = load()
        if variant:
            base = generated_root() / "artifacts" / artifact_id
            for kind in ("html", "pdf"):
                (base / kind / f"{variant}.{kind}").unlink(missing_ok=True)
            if any((base / "pdf" / f"{name}.pdf").is_file() for name in VARIANTS):
                return {"deleted": artifact_id, "variant": variant}
        save([item for item in items if item.get("id") != artifact_id])
        discard(artifact_id)
    return {"deleted": artifact_id}
