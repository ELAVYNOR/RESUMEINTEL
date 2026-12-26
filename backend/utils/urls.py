import re
from urllib.parse import urlsplit

LINK_FIELDS = ("github", "linkedin", "portfolio", "live_demo")
_BARE = re.compile(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+([/?#]\S*)?$")


def web_url(value) -> str:
    """Return a plain HTTP(S) URL unchanged, or an empty string."""
    if not isinstance(value, str) or any(c.isspace() or not c.isprintable() for c in value):
        return ""
    try:
        parts = urlsplit(value)
        parts.port
    except ValueError:
        return ""
    return value if parts.scheme in ("http", "https") and parts.hostname else ""


def safe_link(value) -> str:
    """Return a safe printable web link, adding HTTPS to a bare domain."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if web_url(value):
        return value
    return web_url(f"https://{value}") if _BARE.match(value) else ""


def clean_links(record: dict) -> dict:
    return {key: safe_link(value) if key in LINK_FIELDS else value
            for key, value in record.items()}
