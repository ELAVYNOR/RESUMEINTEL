from pathlib import Path

from backend.api.records import list_router

FILE = Path("data/personal/experience.json")

router = list_router("/experience", "Experience", FILE, "Experience")
