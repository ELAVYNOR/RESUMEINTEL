from pathlib import Path

from backend.api.records import list_router

FILE = Path("data/personal/education.json")

router = list_router("/education", "Education", FILE, "Education")
