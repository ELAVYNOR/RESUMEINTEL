"""One place that reads and writes the user's resume data.

LOCAL mode (APP_MODE=local, your machine)
    - Reads the JSON files in data/ exactly like before.
    - If a JSON file is MISSING and DATABASE_URL + OWNER_EMAIL are set, the
      data is read from the database instead.
    - Writes go to the JSON file (never deleted) and are also copied to the
      database for OWNER_EMAIL when a database is configured.

PRODUCTION mode (APP_MODE=production, the live site)
    - Data lives only in the database, under the signed-in user's Google email.
    - A user with no rows yet simply gets empty data.
"""

import copy
import json
import logging
import os
import threading
import uuid
from pathlib import Path

from backend.security.config import is_production
from backend.storage import db
from backend.storage.context import current_email

log = logging.getLogger("resumeai.docstore")

DATA_DIRS = (Path("data/personal"), Path("data/projects"))

DEFAULTS = {
    "profile": {},
    "contact": {},
    "skills": {},
    "summary": {"summary": ""},
    "education": [],
    "experience": [],
    "certifications": [],
    "achievements": [],
    "projects": [],
    "preferences": {},
}


def owner_email() -> str | None:
    value = os.getenv("OWNER_EMAIL", "").strip().lower()
    return value or None


def _key(path) -> str:
    key = Path(path).stem
    if key not in DEFAULTS:
        raise ValueError(f"Unknown data file: {path}")
    return key


def _user() -> str:
    email = current_email()
    if not email:
        raise PermissionError("Sign in required.")
    return email


_locks: dict[tuple[str, str], threading.RLock] = {}
_locks_guard = threading.Lock()


def lock(path) -> threading.RLock:
    """Serialize a user's read-modify-write operation within this process."""
    owner = _user() if is_production() else "local"
    with _locks_guard:
        return _locks.setdefault((owner, _key(path)), threading.RLock())


def read(path):
    """Return the data for a file like Path('data/personal/skills.json')."""
    key = _key(path)

    if is_production():
        return db.get_doc(_user(), key, copy.deepcopy(DEFAULTS[key]))

    file = Path(path)
    if file.is_file():
        return json.loads(file.read_text(encoding="utf-8"))

    owner = owner_email()
    if db.enabled() and owner:
        try:
            data = db.get_doc(owner, key, None)
        except Exception:  # database asleep or unreachable: act as if empty
            log.exception("Could not read %s from the database", key)
            data = None
        if data is not None:
            return data

    return copy.deepcopy(DEFAULTS[key])


def write(path, data) -> None:
    key = _key(path)

    if is_production():
        db.set_doc(_user(), key, data)
        return

    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(f".{file.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, file)
    finally:
        temporary.unlink(missing_ok=True)

    owner = owner_email()
    if db.enabled() and owner:
        try:
            db.set_doc(owner, key, data)
        except Exception:  # the JSON file is already saved; do not fail the request
            log.exception("Could not copy %s to the database", key)


def read_all_personal() -> dict:
    """Everything the resume builder needs (profile, contact, skills, ...)."""
    keys = ("profile", "contact", "skills", "summary", "education",
            "experience", "certifications", "achievements")
    return {key: read(Path(f"data/personal/{key}.json")) for key in keys}


def data_stamp() -> float:
    """Changes whenever this user's data changes (used by caches)."""
    if is_production():
        return db.last_update(_user())

    latest = 0.0
    for folder in DATA_DIRS:
        if folder.exists():
            for file in folder.glob("*.json"):
                latest = max(latest, file.stat().st_mtime)

    if latest == 0.0 and db.enabled() and owner_email():
        try:
            latest = db.last_update(owner_email())
        except Exception:
            log.exception("Could not read the data time from the database")
    return latest


def user_tag() -> str:
    """Short, non-reversible id of the current user (for per-user caches)."""
    import hashlib

    email = current_email() if is_production() else (owner_email() or "local")
    return hashlib.sha256((email or "local").encode()).hexdigest()[:24]
