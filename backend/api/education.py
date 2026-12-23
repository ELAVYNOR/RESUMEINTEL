from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.storage import docstore

router = APIRouter(prefix="/education", tags=["Education"])

FILE = Path("data/personal/education.json")


def _check_index(items, index: int) -> None:
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="Education entry not found.")


@router.get("/")
def get_education():
    return docstore.read(FILE)


@router.post("/")
def add_education(data: dict):
    items = docstore.read(FILE)
    items.append(data)
    docstore.write(FILE, items)

    return {"message": "Education Added"}


@router.put("/{index}")
def update_education(index: int, data: dict):
    items = docstore.read(FILE)
    _check_index(items, index)
    items[index] = data
    docstore.write(FILE, items)

    return {"message": "Education Updated"}


@router.delete("/{index}")
def delete_education(index: int):
    items = docstore.read(FILE)
    _check_index(items, index)
    items.pop(index)
    docstore.write(FILE, items)

    return {"message": "Education Deleted"}
