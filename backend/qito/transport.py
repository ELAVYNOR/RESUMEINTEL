"""Pooled HTTP clients with isolated, non-persistent cookie jars."""
import contextlib
import http.cookiejar
import threading

import httpx

_lock = threading.Lock()
_shared = None


def _new(timeout: float, transport=None):
    jar = http.cookiejar.CookieJar(http.cookiejar.DefaultCookiePolicy(allowed_domains=[]))
    return httpx.Client(timeout=timeout, transport=transport, cookies=jar)


def client(transport, timeout: float):
    """Injected test transports get their own client; live calls reuse one client."""
    global _shared
    if transport is not None:
        return _new(timeout, transport)
    with _lock:
        if _shared is None or _shared.is_closed:
            _shared = _new(timeout)
        return contextlib.nullcontext(_shared)
