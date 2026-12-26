from pathlib import Path

from fastapi import APIRouter

from backend.api import validate
from backend.storage import docstore

router = APIRouter(prefix="/contact", tags=["Contact"])

FILE = Path("data/personal/contact.json")


@router.get("/")
def get_contact():
    return docstore.read(FILE)


@router.put("/")
def update_contact(data: dict):
    docstore.write(FILE, validate.contact(data))

    return {"message": "Contact Updated"}
