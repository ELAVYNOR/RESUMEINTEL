"""Sign in with Google (redirect mode). The server verifies Google's token.

Google posts the signed token to /auth/google/redirect, the server verifies
it, then sends the browser back to the app.
Live site (APP_MODE=production): creates the user row and a session cookie.
Local mode: only OWNER_EMAIL may sign in. No session cookie locally.
"""

import os
import re
import time
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from pydantic import BaseModel, Field

from backend.security import accounts
from backend.security.config import is_production
from backend.storage import db

router = APIRouter(prefix="/auth", tags=["Auth"])


class GoogleLogin(BaseModel):
    credential: str = Field(..., min_length=20, max_length=4096)


def _allowed_emails() -> set[str]:
    raw = os.getenv("ALLOWED_EMAILS", "")
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _local_gate(email: str) -> None:
    """Local mode: who may sign in on this computer."""
    if os.getenv("LOCAL_ALLOW_ANY_EMAIL", "").strip().lower() == "true":
        return
    owner = os.getenv("OWNER_EMAIL", "").strip().lower()
    if not owner:
        raise HTTPException(
            status_code=409,
            detail="Set OWNER_EMAIL in your .env to use sign-in locally.",
        )
    if email != owner:
        raise HTTPException(
            status_code=403, detail="This local copy is for its owner only."
        )


def _sign_in(credential: str, request: Request) -> dict:
    """Verify the Google token and apply the rules. Raises HTTPException."""
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        raise HTTPException(status_code=409, detail="Google sign-in is not configured.")

    try:
        info = id_token.verify_oauth2_token(
            credential, google_requests.Request(), client_id
        )
    except ValueError:
        raise HTTPException(status_code=401, detail="Google sign-in failed.")

    email = str(info.get("email", "")).lower()
    if not info.get("email_verified") or not email:
        raise HTTPException(status_code=401, detail="Google email is not verified.")

    user = {
        "sub": str(info["sub"]),
        "email": email,
        "name": str(info.get("name") or email.split("@")[0]),
        "picture": info.get("picture"),
    }
    public = {k: user[k] for k in ("email", "name", "picture")}

    if not is_production():
        _local_gate(email)
        return public

    allowed = _allowed_emails()
    if allowed and email not in allowed:
        raise HTTPException(status_code=403, detail="This account is not invited.")

    db.ensure_user(email, user["name"], user["picture"])
    accounts.clear_password(email)
    request.session.clear()
    request.session["user"] = user
    return public


@router.get("/config")
def auth_config():
    return {
        "mode": "production" if is_production() else "local",
        # Safe to share: the Google client ID is public by design.
        "google_client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip() or None,
    }


@router.post("/google/redirect")
def google_redirect(
    request: Request,
    credential: str = Form(...),
    g_csrf_token: str = Form(""),
):
    """Google posts here after the account is chosen (redirect mode)."""
    cookie = request.cookies.get("g_csrf_token", "")
    if not cookie or cookie != g_csrf_token:
        return RedirectResponse("/?auth_error=" + quote("Sign-in check failed."), 303)

    try:
        _sign_in(credential, request)
    except HTTPException as exc:
        return RedirectResponse("/?auth_error=" + quote(str(exc.detail)), 303)

    return RedirectResponse("/?signed_in=1", 303)


@router.post("/google")
def google_login(body: GoogleLogin, request: Request):
    return _sign_in(body.credential, request)


# ------------------------------------------------ email + password sign-in
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_fails: dict[str, list[float]] = {}


class RegisterBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=8, max_length=128)


class LoginBody(BaseModel):
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


def _clean_email(value: str) -> str:
    email = value.strip().lower()
    if not _EMAIL.match(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return email


def _throttle(key: str) -> None:
    now = time.time()
    recent = [t for t in _fails.get(key, []) if now - t < 900]
    _fails[key] = recent
    if len(recent) >= 5:
        raise HTTPException(
            status_code=429, detail="Too many attempts. Try again in a few minutes."
        )


def _who_may_enter(email: str) -> None:
    if is_production():
        allowed = _allowed_emails()
        if allowed and email not in allowed:
            raise HTTPException(status_code=403, detail="This account is not invited.")
        return
    _local_gate(email)


def _start(request: Request, email: str, name: str) -> dict:
    public = {"email": email, "name": name, "picture": None}
    if is_production():
        request.session.clear()
        request.session["user"] = {"sub": f"pw:{email}", **public}
    return public


@router.post("/register")
def register(body: RegisterBody, request: Request):
    if is_production() and os.getenv("ALLOW_PASSWORD_SIGNUP", "").lower() != "true":
        raise HTTPException(
            status_code=403, detail="Password sign-up is not enabled. Use Google."
        )
    email = _clean_email(body.email)
    _who_may_enter(email)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Enter your name.")
    try:
        accounts.create(email, name, body.password)
    except accounts.AccountExists:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Sign in instead.",
        )
    return _start(request, email, name)


@router.post("/login")
def login(body: LoginBody, request: Request):
    email = _clean_email(body.email)
    key = f"{request.client.host if request.client else '?'}|{email}"
    _throttle(key)

    user = accounts.check(email, body.password)
    if user is None:
        _fails.setdefault(key, []).append(time.time())
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    _who_may_enter(email)
    _fails.pop(key, None)
    return _start(request, email, user["name"])


@router.get("/me")
def me(request: Request):
    user = request.session.get("user") if is_production() else None
    if not user:
        raise HTTPException(status_code=401, detail="Sign in required.")
    return {k: user.get(k) for k in ("email", "name", "picture")}


@router.post("/logout")
def logout(request: Request):
    if is_production():
        request.session.clear()
    return {"message": "Signed out"}


class SetPasswordBody(BaseModel):
    password: str = Field(..., min_length=8, max_length=128)


@router.post("/set-password")
def set_password(body: SetPasswordBody, request: Request):
    """Set a password only AFTER Google has verified this email.

    Password sign-up without verification can pre-claim an address; the only
    safe way to attach password access is from an already-verified session.
    """
    if not is_production():
        raise HTTPException(
            status_code=409,
            detail="Local mode does not use linked passwords.",
        )
    user = request.session.get("user")
    if not user or not user.get("email"):
        raise HTTPException(status_code=401, detail="Sign in with Google first.")
    if str(user.get("sub", "")).startswith("pw:"):
        raise HTTPException(
            status_code=403,
            detail="Verify your email with Google before setting a password.",
        )
    accounts.set_password(user["email"], body.password, user.get("name"))
    return {"message": "Password saved"}
