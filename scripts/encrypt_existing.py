"""Encrypt rows saved before encryption was added. Safe to run many times.
Run from the project root:  python scripts/encrypt_existing.py
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from backend.security import config  # noqa: E402,F401  (loads .env)
from backend.storage import db  # noqa: E402


if not db.enabled() or not os.getenv("KEY_ENCRYPTION_SECRET", "").strip():
    raise SystemExit("Set DATABASE_URL and KEY_ENCRYPTION_SECRET in .env first.")

n = p = 0
with db._get_pool().connection() as connection:
    docs = connection.execute(
        "SELECT user_email, doc_key, data FROM user_documents"
    ).fetchall()
    photos = connection.execute("SELECT user_email FROM user_photos").fetchall()

for email, key, data in docs:
    if isinstance(data, dict) and data.get("_enc") == 1:
        continue
    db.set_doc(email, key, data)
    n += 1

for (email,) in photos:
    photo = db.get_photo(email)
    if photo:
        db.set_photo(email, photo[0], photo[1])
        p += 1

print(f"Encrypted {n} document(s) and re-saved {p} photo(s). Nothing was deleted.")
