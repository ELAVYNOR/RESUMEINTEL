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
from backend.qito import capabilities, reasoning, scheduler, transport  # noqa: E402
from backend.qito.errors import (  # noqa: E402
    Failure, ProviderError, TruncationError, classify, record_attempt)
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
                   json_mode: bool, dropped: set, token_key: str,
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
    if s["reasoning"] and "reasoning" not in dropped:
        payload["reasoning"] = {"effort": s["reasoning"]}
    if json_mode and s["json_mode"] and "response_format" not in dropped:
        payload["response_format"] = {"type": "json_object"}
    return payload


def _extract_text(data: dict) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise ProviderError("OpenRouter API returned an unexpected answer",
                            "invalid_response") from e

    if isinstance(content, list):          # list of parts -> join the text parts
        content = "".join(
            part["text"] for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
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
    s["reasoning"] = reasoning.openrouter_effort(
        diagnostics.current_task(), info, s["reasoning"],
        "OPENROUTER_REASONING_EFFORT" in os.environ)
    if s["json_mode"] and not capabilities.supports(info, "response_format"):
        s["json_mode"] = False
    ceiling = info.get("max_output")
    max_output_tokens = capabilities.clamp(max_output_tokens, ceiling)
    capability_key = ("openrouter", s["base"], s["model"])
    known = capabilities.learned(capability_key)
    dropped = set(known.get("dropped", ()))
    token_key = known.get("token_key", "max_tokens")
    gate = scheduler.gate(*capability_key, api_key=s["api_key"])
    attempts = 0
    adjusted = False
    temporary = 0
    growths = 0
    started = time.perf_counter()

    with transport.client(_transport, _timeout()) as client:
        while True:
            progress.check()
            payload = _build_payload(s, prompt, max_output_tokens, json_mode, dropped, token_key,
                                     image)

            try:
                attempts += 1
                with gate.slot():
                    from backend.qito.live_trace import dispatch
                    dispatch()
                    with measure("provider_dispatch"):
                        response = client.post(url, headers=headers, json=payload,
                                               timeout=budget.call_timeout(_timeout()))
            except httpx.HTTPError as e:
                passing = (isinstance(e, httpx.TransportError)
                           and not isinstance(e, httpx.UnsupportedProtocol))
                record_attempt("openrouter", s["model"], attempts,
                               Failure("network", passing), None)
                if (passing and temporary < MAX_TEMPORARY_RETRIES
                        and budget.remaining_seconds() > 0):
                    temporary += 1
                    budget.reserve(diagnostics.current_task())
                    budget.retry_sleep(temporary)
                    continue
                raise ProviderError(
                    f"OpenRouter API connection error: {type(e).__name__}", "transient"
                ) from e

            code = response.status_code

            if code == 200:
                gate.succeeded()
                with measure("response_parsing"):
                    try:
                        data = response.json()
                    except ValueError as e:
                        raise ProviderError("OpenRouter API returned invalid JSON",
                                            "invalid_json", code) from e
                    diagnostics.chat_usage("openrouter", data)
                    upstream = data.get("error") if isinstance(data, dict) else None
                    if upstream and not data.get("choices"):
                        status = upstream.get("code") if isinstance(upstream, dict) else None
                        kind = classify(status if type(status) is int else None,
                                        response.text).kind
                        raise ProviderError("OpenRouter API reported an upstream error",
                                            kind, status if type(status) is int else code)
                    text = _extract_text(data)
                finish = (data.get("choices") or [{}])[0].get("finish_reason")
                if adjusted:
                    capabilities.remember(capability_key, dropped=tuple(sorted(dropped)),
                                          token_key=token_key)

                # Cut off because the token limit was reached (the model's own
                # "thinking" also uses these tokens). Ask again with more room.
                truncated = finish in TRUNCATED
                larger = capabilities.clamp(
                    capabilities.clamp(max_output_tokens * TOKEN_GROWTH, TOKEN_CAP), ceiling)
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

            try:
                diagnostics.chat_usage("openrouter", response.json(), required=True)
            except (ValueError, RecursionError):
                pass

            body = "See provider dashboard for details"
            sent = [name for name in ("reasoning", "response_format", token_key)
                    if name in payload]
            failure = classify(code, response.text, response.headers, max_wait=_timeout(),
                               sent=sent)
            record_attempt("openrouter", s["model"], attempts, failure, code)

            if failure.kind == "authentication":
                raise ProviderError(
                    f"OpenRouter API key rejected ({code}). Check OPENROUTER_API_KEY.",
                    failure.kind, code, failure.parameter, failure.retry_after)
            if failure.kind == "permission":
                raise ProviderError(f"OpenRouter API permission denied ({code}) for this key or model.",
                                    failure.kind, code, failure.parameter, failure.retry_after)
            if failure.kind == "missing_model":
                raise ProviderError(f"OpenRouter API {code}: model not found. Check OPENROUTER_MODEL.",
                                    failure.kind, code, failure.parameter, failure.retry_after)

            if failure.kind in ("unsupported_parameter", "invalid_request", "payload_too_large"):
                if growths:
                    raise TruncationError(
                        "OpenRouter output was truncated and a larger allowance was refused"
                    )
                if failure.parameter == token_key:
                    if token_key == "max_tokens":
                        budget.reserve(diagnostics.current_task())
                        token_key, adjusted = "max_completion_tokens", True
                        continue
                elif failure.parameter and failure.parameter not in dropped:
                    budget.reserve(diagnostics.current_task())
                    dropped.add(failure.parameter)
                    adjusted = True
                    log.warning("openrouter refused %s, retrying without it",
                                failure.parameter)
                    continue
                raise ProviderError(f"OpenRouter API Error {code} ({failure.kind}): {body}",
                                    failure.kind, code, failure.parameter, failure.retry_after)

            if failure.kind.startswith("rate_limit"):
                gate.throttled(failure.retry_after if failure.retryable else None)
            if (failure.retryable and temporary < MAX_TEMPORARY_RETRIES
                    and budget.remaining_seconds() > 0):
                temporary += 1
                budget.reserve(diagnostics.current_task())
                budget.retry_sleep(failure.retry_after if failure.retry_after is not None
                                   else temporary)
                continue

            raise ProviderError(f"OpenRouter API Error {code}: {body}", failure.kind, code,
                                failure.parameter, failure.retry_after)
