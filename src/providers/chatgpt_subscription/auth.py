"""ChatGPT OAuth: device-code sign-in steps, token exchange, and refresh under a per-user lock.

Refresh tokens are single use, so read, refresh and write happen under `store.user_lock`; a second caller then
finds the fresh tokens already stored and does not POST again.
"""
from __future__ import annotations

import base64
import json
import time
from typing import Any

import httpx

from src.providers.chatgpt_subscription import store
from src.providers.chatgpt_subscription.store import ChatGPTCredentials, ChatGPTUnavailable

ISSUER = "https://auth.openai.com"
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"  # public client id of the OpenAI Codex CLI
DEVICE_PAGE = "/codex/device"
REFRESH_SKEW = 120.0     # refresh when the access token expires within this many seconds
REFRESH_TIMEOUT = 20.0
POLL_TIMEOUT = 15.0
LOGIN_WINDOW = 15 * 60.0
AUTH_CLAIM = "https://api.openai.com/auth"
DEVICE_HINT = (
    "Enable device-code login in ChatGPT: Settings > Security > 'Enable device code authorization for Codex'."
)


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout)


def jwt_claims(token: str) -> dict[str, Any]:
    """The payload of a JWT, decoded without verification and without network (empty when not a JWT)."""
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    try:
        raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        claims = json.loads(raw)
    except ValueError:
        return {}
    return claims if isinstance(claims, dict) else {}


def credentials_from_tokens(tokens: dict[str, Any], previous: ChatGPTCredentials | None = None) -> ChatGPTCredentials:
    """Build credentials from a token-endpoint answer; a missing refresh token keeps the previous one."""
    access = tokens.get("access_token")
    if not isinstance(access, str) or not access:
        raise ChatGPTUnavailable("ChatGPT did not return an access token. Sign in again.", code="chatgpt_not_signed_in")
    claims = jwt_claims(access)
    auth = claims.get(AUTH_CLAIM) if isinstance(claims.get(AUTH_CLAIM), dict) else {}
    refresh = tokens.get("refresh_token") or (previous.refresh_token if previous else "")
    exp = claims.get("exp")
    return ChatGPTCredentials(
        access_token=access,
        account_id=str(auth.get("chatgpt_account_id") or (previous.account_id if previous else "")),
        refresh_token=refresh if isinstance(refresh, str) else "",
        plan=str(auth.get("chatgpt_plan_type") or (previous.plan if previous else "")),
        expires_at=float(exp) if isinstance(exp, (int, float)) else 0.0,
        last_refresh=time.time(),
    )


# ---- device-code sign-in

class DeviceFlowError(Exception):
    """A sign-in step failed; `code` is stable and `hint` says what the user can do."""

    def __init__(self, message: str, code: str, hint: str = "") -> None:
        super().__init__(message)
        self.code, self.hint = code, hint


def request_device_code(*, issuer: str = ISSUER) -> dict[str, Any]:
    """Ask for a user code; returns {device_auth_id, user_code, interval}."""
    try:
        with _client(POLL_TIMEOUT) as client:
            response = client.post(f"{issuer}/api/accounts/deviceauth/usercode", json={"client_id": CLIENT_ID})
    except httpx.HTTPError as exc:
        raise DeviceFlowError(f"OpenAI could not be reached ({type(exc).__name__}).", "chatgpt_unreachable") from exc
    if response.status_code == 429:
        raise DeviceFlowError("OpenAI is rate-limiting sign-in attempts. Try again in a few minutes.", "chatgpt_rate_limited")
    if response.status_code != 200:
        raise DeviceFlowError(
            f"OpenAI refused the device-code request (HTTP {response.status_code}). {DEVICE_HINT}",
            "chatgpt_device_code_refused", DEVICE_HINT)
    data = _json(response)
    if not data.get("user_code") or not data.get("device_auth_id"):
        raise DeviceFlowError("OpenAI sent an incomplete device-code answer.", "chatgpt_device_code_refused", DEVICE_HINT)
    try:
        interval = max(3, int(data.get("interval") or 5))
    except (TypeError, ValueError):
        interval = 5
    return {"device_auth_id": str(data["device_auth_id"]), "user_code": str(data["user_code"]), "interval": interval}


def poll_device_code(device_auth_id: str, user_code: str, *, issuer: str = ISSUER) -> dict[str, Any] | None:
    """One poll: the authorization answer once the user approved, None while pending (HTTP 403/404)."""
    try:
        with _client(POLL_TIMEOUT) as client:
            response = client.post(
                f"{issuer}/api/accounts/deviceauth/token",
                json={"device_auth_id": device_auth_id, "user_code": user_code})
    except httpx.HTTPError as exc:
        raise DeviceFlowError(f"OpenAI could not be reached ({type(exc).__name__}).", "chatgpt_unreachable") from exc
    if response.status_code in (403, 404):
        return None
    if response.status_code != 200:
        raise DeviceFlowError(f"Sign-in polling failed (HTTP {response.status_code}).", "chatgpt_poll_failed")
    return _json(response)


def exchange_code(authorization: dict[str, Any], *, issuer: str = ISSUER) -> ChatGPTCredentials:
    """Swap the authorization code (with the PKCE verifier from the poll) for tokens."""
    code, verifier = authorization.get("authorization_code"), authorization.get("code_verifier")
    if not code or not verifier:
        raise DeviceFlowError("OpenAI's answer lacked the authorization code.", "chatgpt_exchange_failed")
    try:
        with _client(REFRESH_TIMEOUT) as client:
            response = client.post(f"{issuer}/oauth/token", data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": f"{issuer}/deviceauth/callback",
                "client_id": CLIENT_ID, "code_verifier": verifier})
    except httpx.HTTPError as exc:
        raise DeviceFlowError(f"OpenAI could not be reached ({type(exc).__name__}).", "chatgpt_unreachable") from exc
    if response.status_code == 429:
        raise DeviceFlowError("OpenAI is rate-limiting sign-in attempts. Try again in a few minutes.", "chatgpt_rate_limited")
    if response.status_code != 200:
        raise DeviceFlowError(f"The sign-in could not be completed (HTTP {response.status_code}).", "chatgpt_exchange_failed")
    try:
        return credentials_from_tokens(_json(response))
    except ChatGPTUnavailable as exc:
        raise DeviceFlowError(str(exc), "chatgpt_exchange_failed") from exc


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


# ---- refresh

SIGN_IN_AGAIN = "Your ChatGPT sign-in expired. Sign in again in Settings > Providers."


def _expiring(credentials: ChatGPTCredentials, now: float) -> bool:
    return bool(credentials.expires_at) and credentials.expires_at - now <= REFRESH_SKEW


def refresh(user_id: str, *, issuer: str = ISSUER) -> ChatGPTCredentials:
    """Refresh the user's tokens if they are expiring; the whole read-POST-write runs under the user lock."""
    with store.user_lock(user_id):
        current = store.load(user_id)
        if current is None:
            raise ChatGPTUnavailable("You are not signed in to ChatGPT. Sign in in Settings > Providers.",
                                     code="chatgpt_not_signed_in")
        if not _expiring(current, time.time()):
            return current
        if not current.refresh_token:
            raise ChatGPTUnavailable(SIGN_IN_AGAIN, code="chatgpt_not_signed_in")
        try:
            with _client(REFRESH_TIMEOUT) as client:
                response = client.post(f"{issuer}/oauth/token", data={
                    "grant_type": "refresh_token", "refresh_token": current.refresh_token, "client_id": CLIENT_ID})
        except httpx.HTTPError as exc:
            raise ChatGPTUnavailable(
                f"ChatGPT could not be reached to renew the sign-in ({type(exc).__name__}). Try again.",
                code="chatgpt_unreachable") from exc
        if response.status_code == 429:
            raise ChatGPTUnavailable(
                "ChatGPT is rate-limiting this account (quota). Try again later; no new sign-in is needed.",
                code="chatgpt_quota")
        if response.status_code != 200:
            raise ChatGPTUnavailable(SIGN_IN_AGAIN, code="chatgpt_not_signed_in")
        renewed = credentials_from_tokens(_json(response), previous=current)
        store.save(user_id, renewed)
        return renewed


class CredentialsSource:
    """Fresh credentials for one user: `current()` refreshes when needed and raises ChatGPTUnavailable otherwise."""

    def __init__(self, user_id: str | None, *, issuer: str = ISSUER) -> None:
        self.user_id = user_id
        self.issuer = issuer

    def current(self) -> ChatGPTCredentials:
        user_id = self.user_id
        store.login_dir(user_id)  # fail closed on an unsafe user id before any I/O
        credentials = store.load(user_id)
        if credentials is None:
            raise ChatGPTUnavailable("You are not signed in to ChatGPT. Sign in in Settings > Providers.",
                                     code="chatgpt_not_signed_in")
        if not credentials.account_id:
            raise ChatGPTUnavailable(SIGN_IN_AGAIN, code="chatgpt_not_signed_in")
        if _expiring(credentials, time.time()):
            credentials = refresh(user_id, issuer=self.issuer)
        return credentials
