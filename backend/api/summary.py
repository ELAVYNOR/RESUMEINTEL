from pathlib import Path

from fastapi import APIRouter

from backend.api import validate
from backend.storage import docstore

router = APIRouter(prefix="/summary", tags=["Summary"])

FILE = Path("data/personal/summary.json")


@router.get("/")
def get_summary():
    return docstore.read(FILE)


@router.put("/")
def save_summary(data: dict):
    docstore.write(FILE, validate.record(data))

    return {"message": "Summary Updated"}
