from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.storage import docstore

router = APIRouter(prefix="/achievements", tags=["Achievements"])

FILE = Path("data/personal/achievements.json")


def _check_index(items, index: int) -> None:
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="Achievement not found.")


@router.get("/")
def get_achievements():
    return docstore.read(FILE)


@router.post("/")
def add_achievement(data: dict):
    items = docstore.read(FILE)
    items.append(data)
    docstore.write(FILE, items)

    return {"message": "Achievement Added"}


@router.delete("/{index}")
def delete_achievement(index: int):
    items = docstore.read(FILE)
    _check_index(items, index)
    items.pop(index)
    docstore.write(FILE, items)

    return {"message": "Achievement Deleted"}
