"""The seam between the provider and the sign-in/token storage: what the provider needs from the credentials.

A credentials source is any object with `current()` returning an object with `access_token` and `account_id`
(and optionally `residency`); `current()` refreshes an expiring token itself and raises `NotSignedIn` when the
user has no usable sign-in. `credentials_source` and `is_signed_in` are the hooks the sign-in storage replaces.
"""
from __future__ import annotations

from typing import Protocol

from src.providers.chatgpt_subscription.errors import NotSignedIn

__all__ = ["Credentials", "CredentialsSource", "NotSignedIn", "credentials_source", "is_signed_in"]


class Credentials(Protocol):
    access_token: str
    account_id: str


class CredentialsSource(Protocol):
    def current(self) -> Credentials: ...


def credentials_source(user_id: str | None) -> CredentialsSource | None:
    """The user's credentials source, or None when no sign-in storage is installed.

    Uses `auth.CredentialsSource` when the sign-in module is present; its `current()` raises when not signed in.
    """
    try:
        from src.providers.chatgpt_subscription.auth import CredentialsSource as stored
    except ImportError:
        return None
    return stored(user_id)


def is_signed_in(user_id: str | None) -> bool:
    """Whether the user has stored credentials (never contacts the network)."""
    source = credentials_source(user_id)
    if source is None:
        return False
    try:
        source.current()
    except Exception:  # any ProviderUnavailable: not usable now
        return False
    return True
