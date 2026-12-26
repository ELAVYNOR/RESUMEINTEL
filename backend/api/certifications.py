from pathlib import Path

from backend.api.records import list_router

FILE = Path("data/personal/certifications.json")

router = list_router("/certifications", "Certifications", FILE, "Certification")
