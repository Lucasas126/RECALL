"""Credits and spend of one OpenRouter key, in US dollars.

Read-only GETs of OpenRouter's `/credits` (account balance) and `/key` (spend of this key) endpoints. The key goes
only to openrouter.ai and neither it nor any response body is returned or logged: the result carries amounts only.
When `/credits` is refused, the answer falls back to `/key` alone (spend, plus the key's own limit when it has one).
"""
from __future__ import annotations

import math

import httpx

CREDITS_URL = "https://openrouter.ai/api/v1/credits"
KEY_URL = "https://openrouter.ai/api/v1/key"


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (isinstance(value, float) and not math.isfinite(value)):
        return None
    return float(value)


def _data(payload) -> dict:
    data = payload.get("data") if isinstance(payload, dict) else None
    return data if isinstance(data, dict) else {}


def parse_credits(payload) -> dict | None:
    """`{credits_total, credits_used, credits_remaining, remaining_percent}` or None when the numbers are missing."""
    data = _data(payload)
    total, used = _number(data.get("total_credits")), _number(data.get("total_usage"))
    if total is None or used is None or total < 0 or used < 0:
        return None
    remaining = total - used
    percent = max(0.0, min(100.0, remaining / total * 100)) if total > 0 else 0.0
    return {"credits_total": total, "credits_used": used, "credits_remaining": remaining, "remaining_percent": percent}


def parse_key(payload) -> dict | None:
    """Spend of the key and its own limit (None fields when absent), or None when the key reports no usable numbers."""
    data = _data(payload)
    out = {
        "spend_total": _number(data.get("usage")), "spend_day": _number(data.get("usage_daily")),
        "spend_week": _number(data.get("usage_weekly")), "spend_month": _number(data.get("usage_monthly")),
        "key_limit": _number(data.get("limit")), "key_limit_remaining": _number(data.get("limit_remaining")),
    }
    spend = ("spend_total", "spend_day", "spend_week", "spend_month")
    return out if any(out[name] is not None for name in spend) else None


def _get(url: str, key: str, timeout: float, client: httpx.Client | None):
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    if client is not None:
        return client.get(url, headers=headers, timeout=timeout, follow_redirects=False)
    return httpx.get(url, headers=headers, timeout=timeout, follow_redirects=False)


def _json(response):
    try:
        return response.json()
    except ValueError:
        return None


def fetch_usage(key: str, *, timeout: float = 10.0, client: httpx.Client | None = None) -> dict:
    """`{available: True, ...amounts}` or `{available: False, reason}` (no_key, unauthorized, unreachable)."""
    if not (key or "").strip():
        return {"available": False, "reason": "no_key"}
    try:
        credits_response = _get(CREDITS_URL, key, timeout, client)
        key_response = _get(KEY_URL, key, timeout, client)
    except httpx.HTTPError:
        return {"available": False, "reason": "unreachable"}
    credits = parse_credits(_json(credits_response)) if credits_response.status_code == 200 else None
    spend = parse_key(_json(key_response)) if key_response.status_code == 200 else None
    if credits is None and spend is None:
        refused = {credits_response.status_code, key_response.status_code} <= {401, 403}
        return {"available": False, "reason": "unauthorized" if refused else "unreachable"}
    result = {"available": True, "provider": "openrouter", "label": "OpenRouter"}
    result |= credits or {"credits_total": None, "credits_used": None, "credits_remaining": None, "remaining_percent": None}
    result |= spend or {"spend_total": None, "spend_day": None, "spend_week": None, "spend_month": None,
                        "key_limit": None, "key_limit_remaining": None}
    return result
