import base64
import logging
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

log = logging.getLogger("resumeai.openrouter")

ROOT_DIR = Path(__file__).resolve().parents[2]       # same rule as analyzer.py
load_dotenv(ROOT_DIR / ".env")

from backend.ai import budget, diagnostics, progress  # noqa: E402
from backend.qito import capabilities, transport  # noqa: E402
from backend.qito.errors import ProviderError, TruncationError, classify  # noqa: E402
from backend.qito.timing import measure  # noqa: E402
from backend.security.config import is_production  # noqa: E402
from backend.security.request_keys import key_for  # noqa: E402

DEFAULT_BASE = "https://openrouter.ai/api/v1"
TIMEOUT_SECONDS = 60.0
MAX_TEMPORARY_RETRIES = 2
MAX_TOKEN_GROWTHS = 5          # if the answer is cut off, ask again with more room
TOKEN_GROWTH = 3
TRUNCATED = ("length", "max_tokens", "max_output_tokens")
TOKEN_CAP = None  # optional explicit provider ceiling; unknown by default

_transport = None        # tests can put a fake transport here


def _timeout() -> float:
    try:
        return max(5.0, float(os.getenv("LLM_TIMEOUT_SECONDS", str(TIMEOUT_SECONDS))))
    except ValueError:
        return TIMEOUT_SECONDS


def openrouter_settings() -> dict:
    """Read the settings each time, so a changed .env is used after restart only,
    and a missing key is reported when OpenRouter is used (not at server start)."""
    if is_production():
        api_key, model = key_for("openrouter")
    else:
        api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        model = os.getenv("OPENROUTER_MODEL", "").strip()

    return {
        "api_key": api_key,
        "model": model,
        "base": DEFAULT_BASE,
        "reasoning": os.getenv("OPENROUTER_REASONING_EFFORT", "low").strip(),
        "json_mode": os.getenv("OPENROUTER_JSON_MODE", "0").strip() == "1",
    }


def openrouter_available() -> bool:
    s = openrouter_settings()
    return bool(s["api_key"] and s["model"])


def _build_payload(s: dict, prompt: str, max_output_tokens: int,
                   json_mode: bool, simple: bool, token_key: str,
                   image: bytes | None = None) -> dict:
    content = prompt
    if image:
        url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": url}}]
    payload = {
        "model": s["model"],
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.3,
        "provider": {"allow_fallbacks": False},
        token_key: max_output_tokens,
    }
    if not simple:
        # Optional extras. Dropped automatically if the API refuses them.
        if s["reasoning"]:
            payload["reasoning"] = {"effort": s["reasoning"]}
        if json_mode and s["json_mode"]:
            payload["response_format"] = {"type": "json_object"}
    return payload


def _extract_text(data: dict) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError("OpenRouter API returned an unexpected answer") from e

    if isinstance(content, list):          # list of parts -> join the text parts
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    return str(content or "").strip()


def openrouter_generate(prompt: str, max_output_tokens: int = 1200, json_mode: bool = False,
                  image: bytes | None = None) -> str:
    s = openrouter_settings()

    if not s["api_key"]:
        raise RuntimeError("OPENROUTER_API_KEY not found in .env")
    if not s["model"]:
        raise RuntimeError("OPENROUTER_MODEL not found in .env")

    url = f"{s['base']}/chat/completions"
    headers = {
        "Authorization": f"Bearer {s['api_key']}",
        "Content-Type": "application/json",
    }

    if _transport is None:
        capabilities.prefetch_openrouter(s["base"])
    info = capabilities.metadata(s["base"], s["model"])
    if s["reasoning"] and not capabilities.supports(info, "reasoning"):
        s["reasoning"] = ""
    if s["json_mode"] and not capabilities.supports(info, "response_format"):
        s["json_mode"] = False
    ceiling = info.get("max_output")
    max_output_tokens = capabilities.clamp(max_output_tokens, ceiling)
    capability_key = ("openrouter", s["base"], s["model"])
    known = capabilities.learned(capability_key)
    simple = known.get("simple", False)
    token_key = known.get("token_key", "max_tokens")
    adjusted = False
    temporary = 0
    growths = 0
    started = time.perf_counter()

    with transport.client(_transport, _timeout()) as client:
        while True:
            progress.check()
            payload = _build_payload(s, prompt, max_output_tokens, json_mode, simple, token_key,
                                     image)

            try:
                from backend.qito.live_trace import dispatch
                dispatch()
                with measure("provider_dispatch"):
                    response = client.post(url, headers=headers, json=payload,
                                           timeout=budget.call_timeout(_timeout()))
            except httpx.HTTPError as e:
                if temporary < MAX_TEMPORARY_RETRIES and budget.remaining_seconds() > 0:
                    temporary += 1
                    budget.reserve(diagnostics.current_task())
                    budget.retry_sleep(temporary)
                    continue
                raise ProviderError(
                    f"OpenRouter API connection error: {type(e).__name__}", "transient"
                ) from e

            code = response.status_code

            if code == 200:
                with measure("response_parsing"):
                    try:
                        data = response.json()
                    except ValueError as e:
                        raise ProviderError("OpenRouter API returned invalid JSON",
                                            "invalid_json", code) from e
                    text = _extract_text(data)
                finish = (data.get("choices") or [{}])[0].get("finish_reason")
                usage = data.get("usage") or {}
                diagnostics.usage(
                    "openrouter", usage.get("prompt_tokens"), usage.get("completion_tokens"),
                    total=usage.get("total_tokens"),
                    reasoning=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                    model=data.get("model"),
                )
                if adjusted:
                    capabilities.remember(capability_key, simple=simple, token_key=token_key)

                # Cut off because the token limit was reached (the model's own
                # "thinking" also uses these tokens). Ask again with more room.
                truncated = finish in TRUNCATED
                larger = capabilities.clamp(
                    capabilities.clamp(max_output_tokens * TOKEN_GROWTH, TOKEN_CAP), ceiling
                )
                if truncated and growths < MAX_TOKEN_GROWTHS and larger > max_output_tokens:
                    growths += 1
                    budget.reserve(diagnostics.current_task())
                    max_output_tokens = larger
                    log.warning("openrouter answer cut off (%s), retrying with max tokens=%d",
                                finish, max_output_tokens)
                    continue

                log.info("openrouter ok %.1fs model=%s finish=%s prompt_chars=%d",
                         time.perf_counter() - started, data.get("model") or s["model"], finish,
                         len(prompt))
                if truncated:
                    raise TruncationError("OpenRouter returned empty or truncated output")
                if not text:
                    raise ProviderError("OpenRouter returned empty or truncated output",
                                        "invalid_response", code)
                return text

            body = "See provider dashboard for details"
            failure = classify(code, response.text, response.headers, max_wait=_timeout())

            if failure.kind == "authentication":
                raise ProviderError(
                    f"OpenRouter API key rejected ({code}). Check OPENROUTER_API_KEY. {body}",
                    failure.kind, code,
                )

            if code == 404:
                raise ProviderError(f"OpenRouter API 404. Check OPENROUTER_MODEL. {body}",
                                    failure.kind, code)

            if code == 400:
                if growths:
                    raise TruncationError(
                        "OpenRouter output was truncated and a larger allowance was refused"
                    )
                if not simple:
                    budget.reserve(diagnostics.current_task())
                    simple = adjusted = True
                    log.warning("openrouter 400, retrying without optional settings")
                    continue
                if token_key == "max_tokens":
                    budget.reserve(diagnostics.current_task())
                    token_key = "max_completion_tokens"
                    adjusted = True
                    log.warning("openrouter 400, retrying with max_completion_tokens")
                    continue
                raise ProviderError(f"OpenRouter API Error 400: {body}", failure.kind, code)

            if (failure.retryable and temporary < MAX_TEMPORARY_RETRIES
                    and budget.remaining_seconds() > 0):
                temporary += 1
                budget.reserve(diagnostics.current_task())
                budget.retry_sleep(failure.retry_after if failure.retry_after is not None
                                   else temporary)
                continue

            raise ProviderError(f"OpenRouter API Error {code}: {body}", failure.kind, code)
