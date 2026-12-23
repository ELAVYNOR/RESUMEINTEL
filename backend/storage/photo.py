"""Profile photo: PNG or JPG, at most 5 MB, stored resized as a small JPEG.

Local mode : the photo is the single image in assets/ (as before). The
             database copy for OWNER_EMAIL is used only if assets/ has none.
Production : the photo lives in the database under the user's email.
"""

import io
import logging
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from backend.core.config import BASE_DIR
from backend.security.config import is_production
from backend.storage import db
from backend.storage.context import current_email
from backend.storage.docstore import owner_email

log = logging.getLogger("resumeai.photo")

MAX_BYTES = 5 * 1024 * 1024
ASSETS_DIR = BASE_DIR / "assets"
EXTENSIONS = {".jpg", ".jpeg", ".png"}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"

Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse "decompression bomb" images


class PhotoRejected(ValueError):
    """The upload is not an acceptable photo (message is safe to show)."""


def process(raw: bytes) -> bytes:
    """Validate an upload and return a clean, resized JPEG."""
    if not raw:
        raise PhotoRejected("The file is empty.")
    if len(raw) > MAX_BYTES:
        raise PhotoRejected("The photo must be 5 MB or smaller.")
    if not (raw.startswith(PNG_MAGIC) or raw.startswith(JPEG_MAGIC)):
        raise PhotoRejected("Only PNG or JPG photos are allowed.")

    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        raise PhotoRejected("That file is not a valid image.")

    if image.format not in ("PNG", "JPEG"):
        raise PhotoRejected("Only PNG or JPG photos are allowed.")

    image = ImageOps.exif_transpose(image)  # also drops GPS and other metadata on save

    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.split()[-1])
        image = background
    else:
        image = image.convert("RGB")

    image.thumbnail((800, 1000))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()


def _assets_photos() -> list[Path]:
    if not ASSETS_DIR.is_dir():
        return []
    return sorted(
        f for f in ASSETS_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in EXTENSIONS
    )


def _db_email() -> str | None:
    if is_production():
        return current_email()
    return owner_email() if db.enabled() else None


def save(jpeg: bytes) -> None:
    if is_production():
        db.set_photo(current_email(), jpeg)
        return

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for old in _assets_photos():          # keep exactly ONE photo in assets/
        old.unlink(missing_ok=True)
    (ASSETS_DIR / "profile.jpg").write_bytes(jpeg)

    owner = _db_email()
    if owner:
        try:
            db.set_photo(owner, jpeg)
        except Exception:
            log.exception("Could not copy the photo to the database")


def load() -> tuple[bytes, str] | None:
    """(bytes, content_type) of the photo to show, or None."""
    if not is_production():
        photos = _assets_photos()
        if len(photos) == 1:
            kind = "image/png" if photos[0].suffix.lower() == ".png" else "image/jpeg"
            return photos[0].read_bytes(), kind

    email = _db_email()
    if not email:
        return None
    try:
        return db.get_photo(email)
    except Exception:
        if is_production():
            raise
        log.exception("Could not read the photo from the database")
        return None


def available() -> bool:
    if not is_production() and _assets_photos():
        return True  # the generator reports "more than one photo" itself
    return load() is not None


def delete() -> None:
    if not is_production():
        for old in _assets_photos():
            old.unlink(missing_ok=True)
    email = _db_email()
    if email:
        db.delete_photo(email)
