"""Provider capabilities from documented metadata and observed refusals."""
import threading
import time

import httpx

_lock = threading.Lock()
_learned: dict = {}
_catalog: dict = {}
_fetching: set = set()
_refreshed: dict = {}
CATALOG_TTL = 3600


def learned(key: tuple) -> dict:
    with _lock:
        return dict(_learned.get(key, {}))


def remember(key: tuple, **values) -> None:
    with _lock:
        _learned.setdefault(key, {}).update(values)


def reset() -> None:
    with _lock:
        _learned.clear()
        _catalog.clear()
        _fetching.clear()
        _refreshed.clear()


def _positive(value):
    return value if type(value) is int and value > 0 else None


def parse_catalog(data: dict) -> dict:
    result = {}
    rows = data.get("data") if isinstance(data, dict) else None
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        supported = row.get("supported_parameters")
        top = row.get("top_provider") if isinstance(row.get("top_provider"), dict) else {}
        result[row["id"]] = {
            "supported": frozenset(map(str, supported)) if isinstance(supported, list) else None,
            "max_output": _positive(top.get("max_completion_tokens")),
            "context": _positive(row.get("context_length")),
        }
    return result


def fetch_openrouter(base: str, transport=None) -> bool:
    try:
        with httpx.Client(timeout=10.0, transport=transport) as client:
            response = client.get(f"{base}/models")
        response.raise_for_status()
        catalog = parse_catalog(response.json())
    except (httpx.HTTPError, ValueError):
        return False
    with _lock:
        _catalog[base] = catalog
        _refreshed[base] = time.monotonic()
    return True


def prefetch_openrouter(base: str) -> None:
    """Fetch metadata in the background so requests never wait for the catalog."""
    with _lock:
        if base in _fetching or (
            base in _catalog and time.monotonic() - _refreshed.get(base, 0) < CATALOG_TTL
        ):
            return
        _fetching.add(base)

    def work():
        try:
            fetch_openrouter(base)
        finally:
            with _lock:
                _fetching.discard(base)

    threading.Thread(target=work, daemon=True).start()


def metadata(base: str, model: str) -> dict:
    with _lock:
        table = _catalog.get(base, {})
        return dict(table.get(model) or {})


def supports(info: dict, parameter: str) -> bool:
    """Unknown capability metadata counts as supported; refusals teach us otherwise."""
    supported = info.get("supported")
    return supported is None or parameter in supported


def clamp(requested: int, ceiling: int | None) -> int:
    return min(requested, ceiling) if ceiling else requested
