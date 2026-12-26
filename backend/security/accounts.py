"""Email + password accounts. Local: a JSON file. Production: Neon."""

import json
import os
import threading
from pathlib import Path

from backend.security.config import is_production
from backend.security.passwords import DUMMY_HASH, hash_password, verify_password
from backend.storage import db

_FILE = Path(os.getenv("LOCAL_ACCOUNTS_FILE", ".local_accounts.json"))
_lock = threading.Lock()
_table_ready = False

_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_credentials (
    email         text PRIMARY KEY
                  REFERENCES users(email) ON DELETE CASCADE ON UPDATE CASCADE,
    password_hash text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
)
"""
_MIGRATE = ("ALTER TABLE user_credentials ADD COLUMN IF NOT EXISTS "
            "verified boolean NOT NULL DEFAULT false")


class AccountExists(Exception):
    pass


# ------------------------------------------------------------ local file
def _read_file() -> dict:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _write_file(data: dict) -> None:
    tmp = _FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, _FILE)


# ------------------------------------------------------------ database
def _prepare() -> None:
    global _table_ready
    if not _table_ready:
        with db._get_pool().connection() as conn:
            conn.execute(_SCHEMA)
            conn.execute(_MIGRATE)
        _table_ready = True


# ---------------------------------------------------------------- public
def create(email: str, name: str, password: str) -> None:
    """Create an account. Raises AccountExists if the email is taken."""
    pw_hash = hash_password(password)

    if not is_production():
        with _lock:
            data = _read_file()
            if email in data:
                raise AccountExists()
            data[email] = {"name": name, "password_hash": pw_hash}
            _write_file(data)
        return

    _prepare()
    with db._get_pool().connection() as conn:
        if conn.execute("SELECT 1 FROM users WHERE email = %s", (email,)).fetchone():
            raise AccountExists()
    db.ensure_user(email, name, None)
    with db._get_pool().connection() as conn:
        conn.execute(
            "INSERT INTO user_credentials (email, password_hash) VALUES (%s, %s)",
            (email, pw_hash),
        )


def check(email: str, password: str) -> dict | None:
    """Return {email, name} if the password is right, otherwise None."""
    if not is_production():
        record = _read_file().get(email)
        stored = record["password_hash"] if record else DUMMY_HASH
        ok = verify_password(password, stored)
        return {"email": email, "name": record["name"]} if (record and ok) else None

    _prepare()
    with db._get_pool().connection() as conn:
        row = conn.execute(
            "SELECT u.name, c.password_hash FROM user_credentials c "
            "JOIN users u ON u.email = c.email WHERE c.email = %s",
            (email,),
        ).fetchone()

    if row is None:
        verify_password(password, DUMMY_HASH)
        return None
    name, stored = (row["name"], row["password_hash"]) if isinstance(row, dict) else row
    if not verify_password(password, stored):
        return None
    db.ensure_user(email, name, None)
    return {"email": email, "name": name or email.split("@")[0]}


def clear_password(email: str) -> None:
    """Drop the password credential. Google sign-in proves ownership of the
    email, so any password set before that proof (e.g. by someone
    pre-registering the address) must stop working."""
    email = email.strip().lower()
    if not is_production():
        with _lock:
            data = _read_file()
            if not (data.get(email) or {}).get("verified") and data.pop(email, None):
                _write_file(data)
        return
    _prepare()
    with db._get_pool().connection() as conn:
        conn.execute(
            "DELETE FROM user_credentials WHERE email = %s AND NOT verified", (email,)
        )


def set_password(email: str, password: str, name: str | None = None) -> None:
    """Set/replace the password for an account that already proved its email
    via Google sign-in (the only safe way to link password access)."""
    email = email.strip().lower()
    pw_hash = hash_password(password)
    if not is_production():
        with _lock:
            data = _read_file()
            record = data.get(email) or {}
            data[email] = {
                "name": name or record.get("name") or email.split("@")[0],
                "password_hash": pw_hash,
                "verified": True,
            }
            _write_file(data)
        return
    _prepare()
    db.ensure_user(email, name, None)
    with db._get_pool().connection() as conn:
        conn.execute(
            "INSERT INTO user_credentials (email, password_hash, verified) "
            "VALUES (%s, %s, true) ON CONFLICT (email) DO UPDATE "
            "SET password_hash = EXCLUDED.password_hash, verified = true",
            (email, pw_hash),
        )
