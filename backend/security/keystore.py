"""Encrypted per-user storage for API keys (Fernet: AES-128-CBC + HMAC).

The database table user_secrets holds only ciphertext. The encryption secret
(KEY_ENCRYPTION_SECRET) lives in the environment, never in the database, so
a database leak alone does not reveal anyone's API keys.
"""

import hashlib
import json
import os
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from backend.storage import db

KEYS_DIR = Path(os.getenv("KEYS_DIR", "data/keys"))  # used only without a database
_lock = threading.Lock()


def _fernet() -> Fernet:
    secret = os.getenv("KEY_ENCRYPTION_SECRET", "").strip()
    if not secret:
        raise RuntimeError("KEY_ENCRYPTION_SECRET is not set.")
    try:
        return Fernet(secret.encode())
    except ValueError as exc:
        raise RuntimeError(
            "KEY_ENCRYPTION_SECRET is not a valid Fernet key. Generate one with: "
            'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        ) from exc


def _path(email: str) -> Path:
    return KEYS_DIR / (hashlib.sha256(email.strip().lower().encode()).hexdigest() + ".enc")


def load(email: str) -> dict:
    if db.enabled():
        token = db.get_secret(email)
    else:
        path = _path(email)
        token = path.read_bytes() if path.is_file() else None

    if not token:
        return {}
    try:
        return json.loads(_fernet().decrypt(token))
    except (InvalidToken, ValueError):
        return {}


def save(email: str, data: dict) -> None:
    token = _fernet().encrypt(json.dumps(data).encode())

    if db.enabled():
        db.set_secret(email, token)
        return

    with _lock:
        KEYS_DIR.mkdir(parents=True, exist_ok=True)
        path = _path(email)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(token)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
