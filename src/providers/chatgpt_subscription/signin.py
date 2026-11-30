"""Device-code sign-in for the web UI: `start` returns the code and page, `poll` finishes it once approved."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from src.providers.chatgpt_subscription import auth, store
from src.providers.chatgpt_subscription.status import login_status
from src.utils.i18n import InputError


@dataclass
class _Session:
    device_auth_id: str
    user_code: str
    interval: int
    deadline: float


_sessions: dict[str, _Session] = {}
_lock = threading.Lock()


def start(user_id: str, *, issuer: str = auth.ISSUER) -> dict:
    """Begin a sign-in; returns {verification_url, user_code, expires_in, interval}."""
    store.login_dir(user_id)
    try:
        device = auth.request_device_code(issuer=issuer)
    except auth.DeviceFlowError as exc:
        raise InputError(str(exc), code=exc.code) from exc
    with _lock:
        _sessions[user_id] = _Session(
            device["device_auth_id"], device["user_code"], device["interval"], time.monotonic() + auth.LOGIN_WINDOW)
    return {
        "verification_url": f"{issuer}{auth.DEVICE_PAGE}", "user_code": device["user_code"],
        "expires_in": int(auth.LOGIN_WINDOW), "interval": device["interval"],
    }


def poll(user_id: str, *, issuer: str = auth.ISSUER) -> dict:
    """{"status": "pending"} while waiting; {"status": "ok", ...login status} when done; raises InputError on failure."""
    store.login_dir(user_id)
    with _lock:
        session = _sessions.get(user_id)
    if session is None:
        raise InputError("There is no sign-in in progress. Start it again.", code="chatgpt_login_not_started")
    if time.monotonic() > session.deadline:
        cancel(user_id)
        raise InputError("The sign-in code expired. Start the sign-in again.", code="chatgpt_login_expired")
    try:
        authorization = auth.poll_device_code(session.device_auth_id, session.user_code, issuer=issuer)
        if authorization is None:
            return {"status": "pending"}
        credentials = auth.exchange_code(authorization, issuer=issuer)
    except auth.DeviceFlowError as exc:
        if exc.code != "chatgpt_unreachable":  # a network blip keeps the session so the next poll can retry
            cancel(user_id)
        raise InputError(str(exc), code=exc.code) from exc
    with store.user_lock(user_id):
        store.save(user_id, credentials)
    cancel(user_id)
    return {"status": "ok"} | login_status(user_id)


def cancel(user_id: str) -> None:
    with _lock:
        _sessions.pop(user_id, None)


def sign_out(user_id: str) -> dict:
    cancel(user_id)
    store.remove(user_id)
    return login_status(user_id)
