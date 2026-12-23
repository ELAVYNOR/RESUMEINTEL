"""The signed-in user's API keys for the CURRENT request only.

Keys live in a context variable, so one user's keys can never be seen by
another user's request. Nothing here is logged or returned to the browser.
"""

import contextvars

_keys: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "user_api_keys", default=None
)


def set_request_keys(keys: dict | None):
    return _keys.set(keys or {})


def key_for(provider: str) -> tuple[str, str]:
    """Return (api_key, model) for this request, or ("", "")."""
    entry = (_keys.get() or {}).get(provider) or {}
    return str(entry.get("api_key", "")), str(entry.get("model", ""))
