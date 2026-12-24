"""Neon (Postgres) access. The connection string comes from DATABASE_URL only.

Tables (all linked to users.email by a foreign key, so deleting a user
deletes everything that belongs to them):

    users            one row per Google account (email is the key)
    user_documents   profile, contact, skills, ... (one JSON document each)
    user_photos      the resized profile photo
    user_secrets     the encrypted API keys
"""

import base64
import json
import logging
import os
import threading

import backend.security.config  # noqa: F401  (loads .env before we read it)

log = logging.getLogger("resumeai.db")

DOC_KEYS = (
    "profile", "contact", "skills", "summary", "education",
    "experience", "certifications", "achievements", "projects",
)

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS users (
    email       text PRIMARY KEY,
    name        text,
    picture     text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    last_login  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_documents (
    user_email  text NOT NULL REFERENCES users(email) ON DELETE CASCADE ON UPDATE CASCADE,
    doc_key     text NOT NULL CHECK (doc_key IN ({", ".join(repr(k) for k in DOC_KEYS)})),
    data        jsonb NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_email, doc_key)
);

CREATE TABLE IF NOT EXISTS user_photos (
    user_email   text PRIMARY KEY REFERENCES users(email) ON DELETE CASCADE ON UPDATE CASCADE,
    content_type text NOT NULL,
    data         bytea NOT NULL,
    updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_secrets (
    user_email  text PRIMARY KEY REFERENCES users(email) ON DELETE CASCADE ON UPDATE CASCADE,
    ciphertext  bytea NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
"""

_pool = None
_lock = threading.Lock()
_known_users: set[str] = set()


def enabled() -> bool:
    return bool(os.getenv("DATABASE_URL", "").strip())


def _get_pool():
    global _pool
    with _lock:
        if _pool is None:
            from psycopg_pool import ConnectionPool  # imported only when used

            _pool = ConnectionPool(
                conninfo=os.environ["DATABASE_URL"].strip(),
                min_size=1,
                max_size=int(os.getenv("DB_POOL_SIZE", "5")),
                timeout=30,
                # autocommit: each statement is its own transaction.
                # prepare_threshold=None: works with Neon's pooled (pgbouncer) URL.
                kwargs={"autocommit": True, "prepare_threshold": None},
                # Neon sleeps when idle: test a connection before handing it out.
                check=ConnectionPool.check_connection,
                open=True,
            )
        return _pool


def init_schema() -> None:
    with _get_pool().connection() as conn:
        conn.execute(SCHEMA)
    log.info("database schema ready")


def _norm(email: str) -> str:
    return email.strip().lower()


# ------------------------------------------------- encryption at rest
# Each user's data uses a key derived from the environment secret and their
# normalized email. Existing plaintext rows stay readable until next saved.
PHOTO_MAGIC = b"RAI1:"


def _fernet_for(email: str):
    master = os.getenv("KEY_ENCRYPTION_SECRET", "").strip()
    if not master:
        return None
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=b"resumeai-data:" + _norm(email).encode(),
    ).derive(master.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def _seal(email: str, data):
    f = _fernet_for(email)
    if f is None:
        return data
    token = f.encrypt(json.dumps(data, ensure_ascii=False).encode()).decode()
    return {"_enc": 1, "v": token}


def _open(email: str, data):
    if isinstance(data, dict) and data.get("_enc") == 1 and "v" in data:
        f = _fernet_for(email)
        if f is None:
            raise RuntimeError("KEY_ENCRYPTION_SECRET is needed to read this data.")
        from cryptography.fernet import InvalidToken

        try:
            return json.loads(f.decrypt(data["v"].encode()))
        except InvalidToken as error:
            raise RuntimeError(
                "Stored data cannot be decrypted: wrong KEY_ENCRYPTION_SECRET."
            ) from error
    return data


def _seal_bytes(email: str, raw: bytes) -> bytes:
    f = _fernet_for(email)
    return raw if f is None else PHOTO_MAGIC + f.encrypt(raw)


def _open_bytes(email: str, raw: bytes) -> bytes:
    if not raw.startswith(PHOTO_MAGIC):
        return raw
    f = _fernet_for(email)
    if f is None:
        raise RuntimeError("KEY_ENCRYPTION_SECRET is needed to read this photo.")
    from cryptography.fernet import InvalidToken

    try:
        return f.decrypt(raw[len(PHOTO_MAGIC):])
    except InvalidToken as error:
        raise RuntimeError(
            "Stored photo cannot be decrypted: wrong KEY_ENCRYPTION_SECRET."
        ) from error


# ---------------------------------------------------------------- users
def ensure_user(email: str, name: str | None = None, picture: str | None = None) -> None:
    email = _norm(email)
    with _get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO users (email, name, picture) VALUES (%s, %s, %s)
            ON CONFLICT (email) DO UPDATE
               SET last_login = now(),
                   name = COALESCE(EXCLUDED.name, users.name),
                   picture = COALESCE(EXCLUDED.picture, users.picture)
            """,
            (email, name, picture),
        )
    _known_users.add(email)


def _ensure_once(email: str) -> None:
    if email not in _known_users:
        ensure_user(email)


# ------------------------------------------------------------ documents
def get_doc(email: str, key: str, default=None):
    if key not in DOC_KEYS:
        raise ValueError(f"Unknown document: {key}")
    with _get_pool().connection() as conn:
        row = conn.execute(
            "SELECT data FROM user_documents WHERE user_email = %s AND doc_key = %s",
            (_norm(email), key),
        ).fetchone()
    return _open(email, row[0]) if row else default


def set_doc(email: str, key: str, data) -> None:
    from psycopg.types.json import Jsonb

    if key not in DOC_KEYS:
        raise ValueError(f"Unknown document: {key}")
    email = _norm(email)
    _ensure_once(email)
    with _get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO user_documents (user_email, doc_key, data) VALUES (%s, %s, %s)
            ON CONFLICT (user_email, doc_key)
            DO UPDATE SET data = EXCLUDED.data, updated_at = now()
            """,
            (email, key, Jsonb(_seal(email, data))),
        )


def last_update(email: str) -> float:
    """Newest change time (epoch seconds) of this user's documents, 0 if none."""
    with _get_pool().connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(EXTRACT(EPOCH FROM MAX(updated_at)), 0) "
            "FROM user_documents WHERE user_email = %s",
            (_norm(email),),
        ).fetchone()
    return float(row[0])


# --------------------------------------------------------------- photos
def get_photo(email: str):
    with _get_pool().connection() as conn:
        row = conn.execute(
            "SELECT data, content_type FROM user_photos WHERE user_email = %s",
            (_norm(email),),
        ).fetchone()
    return (_open_bytes(_norm(email), bytes(row[0])), row[1]) if row else None


def set_photo(email: str, data: bytes, content_type: str = "image/jpeg") -> None:
    email = _norm(email)
    _ensure_once(email)
    with _get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO user_photos (user_email, content_type, data) VALUES (%s, %s, %s)
            ON CONFLICT (user_email)
            DO UPDATE SET content_type = EXCLUDED.content_type,
                          data = EXCLUDED.data, updated_at = now()
            """,
            (email, content_type, _seal_bytes(email, data)),
        )


def delete_photo(email: str) -> None:
    with _get_pool().connection() as conn:
        conn.execute("DELETE FROM user_photos WHERE user_email = %s", (_norm(email),))


# -------------------------------------------------------------- secrets
def get_secret(email: str) -> bytes | None:
    with _get_pool().connection() as conn:
        row = conn.execute(
            "SELECT ciphertext FROM user_secrets WHERE user_email = %s",
            (_norm(email),),
        ).fetchone()
    return bytes(row[0]) if row else None


def set_secret(email: str, ciphertext: bytes) -> None:
    email = _norm(email)
    _ensure_once(email)
    with _get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO user_secrets (user_email, ciphertext) VALUES (%s, %s)
            ON CONFLICT (user_email)
            DO UPDATE SET ciphertext = EXCLUDED.ciphertext, updated_at = now()
            """,
            (email, ciphertext),
        )


def close_pool() -> None:
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.close()
