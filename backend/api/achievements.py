from pathlib import Path

from backend.api.records import list_router

FILE = Path("data/personal/achievements.json")

router = list_router("/achievements", "Achievements", FILE, "Achievement")
