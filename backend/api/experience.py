from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.storage import docstore

router = APIRouter(prefix="/experience", tags=["Experience"])

FILE = Path("data/personal/experience.json")


def _check_index(items, index: int) -> None:
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="Experience entry not found.")


@router.get("/")
def get_experience():
    return docstore.read(FILE)


@router.post("/")
def add_experience(data: dict):
    items = docstore.read(FILE)
    items.append(data)
    docstore.write(FILE, items)

    return {"message": "Experience Added"}


@router.put("/{index}")
def update_experience(index: int, data: dict):
    items = docstore.read(FILE)
    _check_index(items, index)
    items[index] = data
    docstore.write(FILE, items)

    return {"message": "Experience Updated"}


@router.delete("/{index}")
def delete_experience(index: int):
    items = docstore.read(FILE)
    _check_index(items, index)
    items.pop(index)
    docstore.write(FILE, items)

    return {"message": "Experience Deleted"}
