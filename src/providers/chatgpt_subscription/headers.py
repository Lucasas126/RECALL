"""Request identity for the ChatGPT Codex backend: bearer token, client identity and workspace headers."""
from __future__ import annotations

import base64
import json

from src.utils.version import app_version

BASE_URL = "https://chatgpt.com/backend-api/codex"
ORIGINATOR = "recall"
_AUTH_CLAIM = "https://api.openai.com/auth"


def token_residency(access_token: str) -> str | None:
    """The data-residency claim of an access token (a JWT), or None when it carries none or is not a JWT.

    The token is only decoded, never verified: the backend does that. Workspaces with enforced residency
    answer 401 without the matching header.
    """
    parts = access_token.split(".")
    if len(parts) < 2:
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        claim = payload.get(_AUTH_CLAIM) or {}
        value = claim.get("chatgpt_data_residency") or claim.get("chatgpt_compute_residency")
    except (ValueError, AttributeError):
        return None
    return value.strip() if isinstance(value, str) and value.strip() else None


def request_headers(credentials) -> dict[str, str]:
    """Headers for one request; `credentials` has `access_token` and `account_id` (and optionally `residency`)."""
    headers = {
        "Authorization": f"Bearer {credentials.access_token}",
        "User-Agent": f"RECALL/{app_version()}",
        "originator": ORIGINATOR,
    }
    if credentials.account_id:
        headers["ChatGPT-Account-ID"] = credentials.account_id
    residency = getattr(credentials, "residency", None) or token_residency(credentials.access_token)
    if residency:
        headers["x-openai-internal-codex-residency"] = residency
    return headers
