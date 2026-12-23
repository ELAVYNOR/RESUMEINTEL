from pathlib import Path

from fastapi import APIRouter

from backend.storage import docstore

router = APIRouter(prefix="/skills", tags=["Skills"])

FILE = Path("data/personal/skills.json")


@router.get("/")
def get_skills():
    return docstore.read(FILE)


@router.put("/")
def save_skills(data: dict):
    docstore.write(FILE, data)

    return {"message": "Skills Updated"}
