import hashlib
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.ai.snapshot import is_eligible
from backend.api import validate
from backend.storage import docstore

router = APIRouter(prefix="/projects", tags=["Projects"])

FILE = Path("data/projects/projects.json")
SERVER_FIELDS = ("id", "version", "eligible")


def _digest(value) -> str:
    text = json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _with_ids(items: list) -> list:
    """Assign stable IDs to legacy records; persist them on the next write."""
    taken = {item["id"] for item in items
             if isinstance(item, dict) and isinstance(item.get("id"), str)}
    seen, result = set(), []
    for item in items:
        if isinstance(item, dict):
            item = dict(item)
            project_id = item.get("id")
            if not isinstance(project_id, str) or not project_id or project_id in seen:
                base = "prj-" + _digest([item.get("title"), item.get("github")])
                project_id, number = base, 2
                while project_id in seen or project_id in taken:
                    project_id, number = f"{base}-{number}", number + 1
                item["id"] = project_id
            seen.add(project_id)
        result.append(item)
    return result


def _load() -> list:
    return _with_ids(docstore.read(FILE) or [])


def _version(record: dict) -> str:
    """Hash editable content, not selection state."""
    return _digest({key: value for key, value in record.items()
                    if key not in SERVER_FIELDS and key not in ("enabled", "excluded")})


def _find(items: list, ref: str, version: str | None) -> int:
    index = next((n for n, item in enumerate(items)
                  if isinstance(item, dict) and item.get("id") == ref), None)
    if index is None and ref.isdecimal() and int(ref) < len(items):
        index = int(ref)
    if index is None or not isinstance(items[index], dict):
        raise HTTPException(status_code=404, detail="Project not found.")
    if version is not None and version != _version(items[index]):
        raise HTTPException(status_code=409,
                            detail="This project changed. Reload and try again.")
    return index


def _check_title(data: dict) -> None:
    title = data.get("title") if isinstance(data, dict) else None
    if not isinstance(title, str) or not title.strip():
        raise HTTPException(status_code=422, detail="Project title is required.")


def _check_flags(data: dict) -> None:
    for name in ("enabled", "excluded", "featured"):
        if name in data and not isinstance(data[name], bool):
            raise HTTPException(status_code=422, detail=f"'{name}' must be true or false.")


def _clean(data: dict) -> dict:
    return {key: value for key, value in data.items() if key not in SERVER_FIELDS}


@router.get("/")
def get_projects():
    return [{**item, "eligible": is_eligible(item), "version": _version(item)}
            if isinstance(item, dict) else item for item in _load()]


@router.post("/")
def add_project(data: dict):
    _check_title(data)
    _check_flags(data)
    validate.record(_clean(data))
    with docstore.lock(FILE):
        items = _with_ids(_load() + [{"enabled": True, **_clean(data)}])
        docstore.write(FILE, items)

    return {"message": "Project Added", "id": items[-1]["id"]}


@router.put("/{index}")
def update_project(index: str, data: dict, version: str | None = None):
    """Merge fields so omitted saved values are not lost."""
    _check_title(data)
    _check_flags(data)
    validate.record(_clean(data))
    with docstore.lock(FILE):
        items = _load()
        position = _find(items, index, version)
        items[position] = {**items[position], **_clean(data)}
        docstore.write(FILE, items)

    return {"message": "Project Updated"}


@router.patch("/{ref}/selection")
def select_project(ref: str, data: dict):
    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=422, detail="'enabled' must be true or false.")
    with docstore.lock(FILE):
        items = _load()
        index = _find(items, ref, None)
        record = {**items[index], "enabled": enabled}
        if enabled:
            record.pop("excluded", None)
        items[index] = record
        docstore.write(FILE, items)
    return {"message": "Selection Updated", "enabled": enabled, "eligible": is_eligible(record)}


@router.delete("/{index}")
def delete_project(index: str, version: str | None = None):
    with docstore.lock(FILE):
        items = _load()
        items.pop(_find(items, index, version))
        docstore.write(FILE, items)

    return {"message": "Project Deleted"}
