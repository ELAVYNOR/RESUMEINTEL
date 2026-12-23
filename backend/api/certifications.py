from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.storage import docstore

router = APIRouter(prefix="/certifications", tags=["Certifications"])

FILE = Path("data/personal/certifications.json")


def _check_index(items, index: int) -> None:
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="Certification not found.")


@router.get("/")
def get_certifications():
    return docstore.read(FILE)


@router.post("/")
def add_certification(data: dict):
    items = docstore.read(FILE)
    items.append(data)
    docstore.write(FILE, items)

    return {"message": "Certification Added"}


@router.delete("/{index}")
def delete_certification(index: int):
    items = docstore.read(FILE)
    _check_index(items, index)
    items.pop(index)
    docstore.write(FILE, items)

    return {"message": "Certification Deleted"}
