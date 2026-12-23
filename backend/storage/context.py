"""Who is making the current request (set once, after sign-in is checked)."""

import contextvars

_email: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "current_user_email", default=None
)


def set_current_email(email: str | None):
    return _email.set(email.strip().lower() if email else None)


def current_email() -> str | None:
    return _email.get()
