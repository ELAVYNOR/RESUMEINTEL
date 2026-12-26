"""Shape and size checks for user-supplied saved records."""
import re
from urllib.parse import urlsplit
from fastapi import HTTPException

from backend.utils.urls import LINK_FIELDS, safe_link, web_url

MAX_TEXT = 5000
MAX_ITEMS = 200
LIST_FIELDS = (
    "technologies", "highlights", "keywords", "metrics", "responsibilities",
    "features", "architecture", "description",
)


def _fail(message: str) -> None:
    raise HTTPException(status_code=422, detail=message)


def _scalar(name: str, value) -> None:
    if value is None or isinstance(value, (bool, int, float)):
        return
    if not isinstance(value, str):
        _fail(f"'{name}' has an unsupported type.")
    if len(value) > MAX_TEXT:
        _fail(f"'{name}' is too long.")


def record(data: dict) -> dict:
    if len(data) > 60:
        _fail("Too many fields.")
    url = data.get("credential_url")
    if url not in (None, "") and not web_url(url):
        _fail("Credential URL must be a valid http or https link.")
    for name, value in data.items():
        if isinstance(value, list):
            if name not in LIST_FIELDS or len(value) > MAX_ITEMS:
                _fail(f"'{name}' has an unsupported list.")
            for item in value:
                if not isinstance(item, str):
                    _fail(f"'{name}' must contain text only.")
                _scalar(name, item)
        else:
            if name in ("technologies", "highlights", "keywords") and not (
                value is None or isinstance(value, str)
            ):
                _fail(f"'{name}' must be text or a list of text.")
            _scalar(name, value)
        if name in LINK_FIELDS and value not in (None, "") and not safe_link(value):
            _fail(f"'{name}' must be a valid web link.")
    return data


def contact(data: dict) -> dict:
    record(data)
    email = data.get("email")
    if email not in (None, "") and (not isinstance(email, str)
                                    or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)):
        _fail("Enter a valid email address.")
    phone = data.get("phone")
    if phone not in (None, "") and (not isinstance(phone, str)
                                    or not 8 <= len(re.sub(r"\D", "", phone)) <= 15):
        _fail("Enter a phone number with 8 to 15 digits.")
    for field, domain in (("github", "github.com"), ("linkedin", "linkedin.com")):
        value = data.get(field)
        if value not in (None, ""):
            normalized = safe_link(value)
            parts = urlsplit(normalized)
            host = parts.hostname or ""
            if (parts.scheme != "https"
                    or (host.lower() != domain and not host.lower().endswith(f".{domain}"))):
                _fail(f"Enter a valid {field.title()} URL.")
    return data


def skills(data: dict) -> dict:
    if len(data) > 30:
        _fail("Too many skill categories.")
    for category, value in data.items():
        entries = value
        if isinstance(value, dict):
            if not isinstance(value.get("enabled", True), bool):
                _fail(f"'{category}.enabled' must be true or false.")
            entries = value.get("skills", [])
        if not isinstance(entries, list) or len(entries) > MAX_ITEMS:
            _fail(f"'{category}' must be a list of skills.")
        for entry in entries:
            name = entry.get("name") if isinstance(entry, dict) else entry
            if not isinstance(name, str) or len(name) > 100:
                _fail(f"'{category}' contains an invalid skill.")
            if isinstance(entry, dict) and not isinstance(entry.get("enabled", True), bool):
                _fail(f"'{category}.enabled' must be true or false.")
    return data
