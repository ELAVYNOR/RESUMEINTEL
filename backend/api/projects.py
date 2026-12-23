from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.storage import docstore

router = APIRouter(prefix="/projects", tags=["Projects"])

FILE = Path("data/projects/projects.json")


def _check_index(items, index: int) -> None:
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="Project not found.")


def _check_title(data: dict) -> None:
    title = data.get("title") if isinstance(data, dict) else None
    if not isinstance(title, str) or not title.strip():
        raise HTTPException(status_code=422, detail="Project title is required.")


@router.get("/")
def get_projects():
    return docstore.read(FILE)


@router.post("/")
def add_project(data: dict):
    _check_title(data)
    items = docstore.read(FILE)
    items.append(data)
    docstore.write(FILE, items)

    return {"message": "Project Added"}


@router.put("/{index}")
def update_project(index: int, data: dict):
    _check_title(data)
    items = docstore.read(FILE)
    _check_index(items, index)
    items[index] = data
    docstore.write(FILE, items)

    return {"message": "Project Updated"}


@router.delete("/{index}")
def delete_project(index: int):
    items = docstore.read(FILE)
    _check_index(items, index)
    items.pop(index)
    docstore.write(FILE, items)

    return {"message": "Project Deleted"}
