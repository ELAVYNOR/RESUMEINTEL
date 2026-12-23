"""Runs before EVERY route: sign-in check, CSRF check, who-is-this, key loading."""

from fastapi import HTTPException, Request

from backend.security import keystore
from backend.security.config import is_production
from backend.security.request_keys import set_request_keys
from backend.storage.context import set_current_email

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
PUBLIC_PATHS = {
    "/", "/auth/config", "/auth/google", "/auth/google/redirect",
    "/auth/register", "/auth/login", "/auth/logout"
}
# Only these routes call an AI provider, so only they need the user's keys.
KEY_PATH_PREFIXES = ("/generate", "/ai")


async def guard(request: Request) -> None:
    if not is_production():
        return

    # CSRF: browsers cannot add this header on a cross-site form post.
    if (
        request.method not in SAFE_METHODS
        and request.headers.get("x-requested-with") != "resumeai"
        and request.url.path != "/auth/google/redirect"
    ):
        raise HTTPException(status_code=403, detail="Blocked request.")

    if request.url.path in PUBLIC_PATHS:
        return

    user = request.session.get("user")
    if not user or not user.get("email"):
        raise HTTPException(status_code=401, detail="Sign in required.")

    # Every data call from here on belongs to THIS email and nobody else.
    set_current_email(user["email"])

    if request.url.path.startswith(KEY_PATH_PREFIXES):
        set_request_keys(keystore.load(user["email"]))
