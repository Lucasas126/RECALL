"""Sign-in state of one user's ChatGPT subscription for the UI: never tokens, never the account e-mail."""
from __future__ import annotations

import time

from src.providers.chatgpt_subscription import store
from src.providers.chatgpt_subscription.store import ChatGPTUnavailable


def login_status(user_id: str | None) -> dict:
    """{available, logged_in, plan, expires_at, expired}; `available` is False when the user id is refused."""
    try:
        credentials = store.load(user_id)
    except ChatGPTUnavailable as exc:
        if exc.code == "chatgpt_no_own_login":
            return {"available": False, "reason": "no_own_login"}
        return {"available": True, "logged_in": False, "plan": None, "expires_at": None, "expired": False}
    if credentials is None:
        return {"available": True, "logged_in": False, "plan": None, "expires_at": None, "expired": False}
    expired = bool(credentials.expires_at) and credentials.expires_at < time.time() and not credentials.refresh_token
    return {
        "available": True, "logged_in": not expired, "plan": credentials.plan or None,
        "expires_at": credentials.expires_at or None, "expired": expired,
    }
