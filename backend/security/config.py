"""Run mode and startup checks.

APP_MODE=local (default)  your machine: .env keys, JSON files, no sign-in.
APP_MODE=production       the live site: Google sign-in, per-user data in
                          the database, per-user encrypted API keys.

Everything secret (database URL, session secret, encryption secret, Google
client id) is read from the environment / .env file. Nothing is hard-coded.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = two folders above backend/security/config.py
load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def is_production() -> bool:
    return os.getenv("APP_MODE", "local").strip().lower() == "production"


def require_production_secrets() -> None:
    """Refuse to start a production server with missing secrets."""
    missing = [
        name
        for name in (
            "SESSION_SECRET",
            "KEY_ENCRYPTION_SECRET",
            "GOOGLE_CLIENT_ID",
            "DATABASE_URL",
        )
        if not os.getenv(name, "").strip()
    ]
    if missing:
        raise RuntimeError(
            "APP_MODE=production needs these in the environment: " + ", ".join(missing)
        )
    from cryptography.fernet import Fernet

    try:
        Fernet(os.getenv("KEY_ENCRYPTION_SECRET", "").strip().encode())
    except ValueError as exc:
        raise RuntimeError(
            "KEY_ENCRYPTION_SECRET is not a valid Fernet key. Generate one with: "
            'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        ) from exc
