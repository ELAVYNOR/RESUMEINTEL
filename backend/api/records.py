"""List-document CRUD with stable record IDs."""
import hashlib
import json
import uuid

from fastapi import APIRouter, HTTPException

from backend.api import validate
from backend.storage import docstore


def with_ids(items: list) -> list:
    """Give legacy entries a stable ID without writing during a read."""
    seen, result = set(), []
    for item in items:
        if isinstance(item, dict):
            item = dict(item)
            ref = item.get("id")
            if not isinstance(ref, str) or not ref or ref in seen:
                text = json.dumps(item, sort_keys=True, default=str)
                base = "rec-" + hashlib.sha256(text.encode()).hexdigest()[:12]
                ref, number = base, 2
                while ref in seen:
                    ref, number = f"{base}-{number}", number + 1
                item["id"] = ref
            seen.add(ref)
        result.append(item)
    return result


def list_router(prefix: str, tag: str, path, label: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])

    def load() -> list:
        return with_ids(docstore.read(path) or [])

    def find(items: list, ref: str) -> int:
        for position, item in enumerate(items):
            if isinstance(item, dict) and item.get("id") == ref:
                return position
        if ref.isdecimal() and int(ref) < len(items):
            return int(ref)
        raise HTTPException(status_code=404, detail=f"{label} not found. Reload and try again.")

    def clean(data: dict) -> dict:
        return validate.record({key: value for key, value in data.items() if key != "id"})

    @router.get("/")
    def get_items():
        return load()

    @router.post("/")
    def add_item(data: dict):
        item = {**clean(data), "id": f"rec-{uuid.uuid4().hex[:12]}"}
        with docstore.lock(path):
            docstore.write(path, load() + [item])
        return {"message": f"{label} Added", "id": item["id"]}

    @router.put("/{ref}")
    def update_item(ref: str, data: dict):
        changes = clean(data)
        with docstore.lock(path):
            items = load()
            position = find(items, ref)
            items[position] = {**changes, "id": ref}
            docstore.write(path, items)
        return {"message": f"{label} Updated"}

    @router.delete("/{ref}")
    def delete_item(ref: str):
        with docstore.lock(path):
            items = load()
            items.pop(find(items, ref))
            docstore.write(path, items)
        return {"message": f"{label} Deleted"}

    return router
