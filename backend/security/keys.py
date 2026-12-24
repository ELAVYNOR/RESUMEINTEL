"""Save / replace / delete the signed-in user's API keys.

Keys arrive in a POST/PUT body (never in a URL), are stored encrypted, and
are NEVER sent back. The browser only ever sees "saved" and the last 4 chars.
"""

import os
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.security import keystore
from backend.security.config import is_production

router = APIRouter(prefix="/keys", tags=["Keys"])

Provider = Literal["gemini", "meta", "openrouter"]
DEFAULT_MODELS = {"gemini": "gemini-2.5-flash", "meta": "", "openrouter": ""}
KEY_PATTERN = re.compile(r"^[A-Za-z0-9._\-]{20,512}$")
MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/\-]{1,200}$")


class KeyIn(BaseModel):
    api_key: str = Field(..., min_length=20, max_length=512)
    model: str | None = Field(None, max_length=200)


def _user_id(request: Request) -> str:
    return request.session["user"]["email"]


def _status(provider_data: dict | None) -> dict:
    if not provider_data:
        return {"saved": False, "hint": None, "model": None}
    return {
        "saved": True,
        "hint": "•••• " + provider_data["api_key"][-4:],
        "model": provider_data.get("model") or None,
    }


@router.get("")
def get_keys(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"

    if not is_production():
        return {
            "mode": "local",
            "providers": {
                "gemini": {"saved": bool(os.getenv("GOOGLE_API_KEY")), "hint": ".env", "model": os.getenv("GOOGLE_MODEL")},
                "openrouter": {"saved": bool(os.getenv("OPENROUTER_API_KEY")), "hint": ".env", "model": os.getenv("OPENROUTER_MODEL")},
                "meta": {"saved": bool(os.getenv("META_API_KEY")), "hint": ".env", "model": os.getenv("META_MODEL")},
            },
        }

    stored = keystore.load(_user_id(request))
    return {
        "mode": "production",
        "providers": {name: _status(stored.get(name)) for name in ("gemini", "meta", "openrouter")},
    }


@router.put("/{provider}")
def save_key(provider: Provider, body: KeyIn, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"

    if not is_production():
        raise HTTPException(status_code=409, detail="Local mode uses the keys in your .env file.")

    api_key = body.api_key.strip()
    model = (body.model or DEFAULT_MODELS[provider]).strip()

    if not KEY_PATTERN.match(api_key):
        raise HTTPException(status_code=400, detail="That does not look like a valid API key.")
    if not model or not MODEL_PATTERN.match(model):
        raise HTTPException(status_code=400, detail="Enter the model name for this provider.")

    user_id = _user_id(request)
    stored = keystore.load(user_id)
    stored[provider] = {"api_key": api_key, "model": model}
    keystore.save(user_id, stored)

    return _status(stored[provider])


@router.delete("/{provider}")
def delete_key(provider: Provider, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"

    if not is_production():
        raise HTTPException(status_code=409, detail="Local mode uses the keys in your .env file.")

    user_id = _user_id(request)
    stored = keystore.load(user_id)
    stored.pop(provider, None)
    keystore.save(user_id, stored)

    return _status(None)
