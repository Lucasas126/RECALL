"""Plan usage of one ChatGPT subscription login (5-hour and weekly windows), as a percentage.

Read-only GET of ChatGPT's (unofficial) usage endpoint, the one the Codex client uses. The bearer token goes only
to chatgpt.com and neither it nor the response body is returned or logged: the result carries percentages and
reset times only. Windows are told apart by their length (`limit_window_seconds`), never by position.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

import httpx

from src.providers.chatgpt_subscription.auth import CredentialsSource
from src.providers.chatgpt_subscription.headers import request_headers
from src.providers.provider import ProviderUnavailable

USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
# window length in seconds -> label shared with the Claude meter
WINDOW_SECONDS = {18000: "session", 604800: "week"}


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (isinstance(value, float) and not math.isfinite(value)):
        return None
    try:
        return float(value)
    except OverflowError:
        return None


def parse_usage(payload) -> list[dict]:
    """The 5-hour and weekly windows that are present and valid: [{key, percent, resets_at}] (percent 0-100)."""
    limit = payload.get("rate_limit") if isinstance(payload, dict) else None
    if not isinstance(limit, dict):
        return []
    found: dict[str, dict] = {}
    for name in ("primary_window", "secondary_window"):
        window = limit.get(name)
        if not isinstance(window, dict):
            continue
        seconds = _number(window.get("limit_window_seconds"))
        key = WINDOW_SECONDS.get(int(seconds)) if seconds is not None and seconds == int(seconds) else None
        percent = _number(window.get("used_percent"))
        if key is None or key in found or percent is None or not 0 <= percent <= 100:
            continue
        resets = None
        stamp = _number(window.get("reset_at"))
        if stamp is not None and stamp > 0:
            try:
                resets = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
            except (OverflowError, OSError, ValueError):
                resets = None
        found[key] = {"key": key, "percent": percent, "resets_at": resets}
    return [found[key] for key in ("session", "week") if key in found]


def fetch_usage(user_id: str, *, timeout: float = 10.0, client: httpx.Client | None = None) -> dict:
    """`{available: True, windows}` or `{available: False, reason}` (not_signed_in, unauthorized, unreachable)."""
    try:
        headers = request_headers(CredentialsSource(user_id).current()) | {"Accept": "application/json"}
    except ProviderUnavailable:
        return {"available": False, "reason": "not_signed_in"}
    try:
        if client is not None:
            response = client.get(USAGE_URL, headers=headers, timeout=timeout, follow_redirects=False)
        else:
            response = httpx.get(USAGE_URL, headers=headers, timeout=timeout, follow_redirects=False)
    except httpx.HTTPError:
        return {"available": False, "reason": "unreachable"}
    if response.status_code in (401, 403):
        return {"available": False, "reason": "unauthorized"}
    if response.status_code != 200:
        return {"available": False, "reason": "unreachable"}
    try:
        windows = parse_usage(response.json())
    except ValueError:
        return {"available": False, "reason": "unreachable"}
    if not windows:
        return {"available": False, "reason": "unreachable"}
    return {"available": True, "windows": windows,
            "provider": "chatgpt_subscription", "label": "ChatGPT subscription"}
