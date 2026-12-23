"""Where this user's generated files live.

Local mode: generated/                   (unchanged)
Production: generated/u/<private id>/    (one folder per user)

The browser always uses the same URLs (/generated/html/resume.html). In
production the server maps them to the signed-in user's folder, so nobody
can open another person's resume.
"""

from pathlib import Path

from backend.security.config import is_production
from backend.storage.context import current_email
from backend.storage.docstore import user_tag


def generated_root() -> Path:
    if is_production():
        if not current_email():
            raise PermissionError("Sign in required.")
        return Path("generated") / "u" / user_tag()
    return Path("generated")


def out_dir(sub: str) -> Path:
    folder = generated_root() / sub
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def public_path(path) -> str:
    """'generated/u/ab12/html/resume.html' -> 'generated/html/resume.html'."""
    return "generated/" + Path(path).relative_to(generated_root()).as_posix()
