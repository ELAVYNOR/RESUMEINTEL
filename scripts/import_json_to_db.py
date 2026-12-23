"""Copy your existing JSON data (and photo) into the Neon database.

Run once from the project root:

    python scripts/import_json_to_db.py                # uses OWNER_EMAIL from .env
    python scripts/import_json_to_db.py you@gmail.com  # or pass the email

Reads DATABASE_URL (and OWNER_EMAIL) from .env only. Your JSON files and
photo are NOT changed or deleted. Safe to run again: it overwrites the
database copy with what is in the JSON files.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from backend.security import config  # noqa: E402,F401  (loads .env)
from backend.storage import db, photo  # noqa: E402


def main() -> int:
    email = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("OWNER_EMAIL", "")).strip().lower()

    if not db.enabled():
        print("DATABASE_URL is missing. Add it to your .env file.")
        return 1
    if not email or "@" not in email:
        print("Give the Google email: set OWNER_EMAIL in .env or pass it as an argument.")
        return 1

    db.init_schema()
    db.ensure_user(email)
    print(f"User: {email}")

    copied = 0
    for key in db.DOC_KEYS:
        folder = "projects" if key == "projects" else "personal"
        file = ROOT / "data" / folder / f"{key}.json"
        if not file.is_file():
            print(f"  skip   {key}.json (not found)")
            continue
        db.set_doc(email, key, json.loads(file.read_text(encoding="utf-8")))
        print(f"  copied {key}.json")
        copied += 1

    photos = photo._assets_photos()
    if len(photos) == 1:
        try:
            db.set_photo(email, photo.process(photos[0].read_bytes()))
            print(f"  copied photo {photos[0].name}")
        except photo.PhotoRejected as error:
            print(f"  photo skipped: {error}")
    elif photos:
        print("  photo skipped: keep exactly one image in assets/")
    else:
        print("  skip   photo (assets/ is empty)")

    print(f"Done. {copied} data file(s) are now in the database. JSON files were left untouched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
