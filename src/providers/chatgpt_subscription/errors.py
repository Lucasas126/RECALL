"""Errors of the ChatGPT subscription provider; all are `ProviderUnavailable` with an actionable message."""
from __future__ import annotations

from src.providers.provider import ProviderUnavailable


class ChatGPTSubscriptionError(ProviderUnavailable):
    """The ChatGPT backend could not serve the request."""


class NotSignedIn(ChatGPTSubscriptionError):
    """No usable ChatGPT sign-in: never signed in, or ChatGPT rejected the stored token (HTTP 401)."""


class AccessDenied(ChatGPTSubscriptionError):
    """ChatGPT refused the request for this account or workspace (HTTP 403)."""


class UsageLimitReached(ChatGPTSubscriptionError):
    """The ChatGPT plan's usage limit (or the rate limit) is exhausted; waiting is the only fix."""


class ResponseFailed(ChatGPTSubscriptionError):
    """The response stream ended with `response.failed`, `response.incomplete` or an `error` event."""


class BackendUnreachable(ChatGPTSubscriptionError):
    """The ChatGPT backend could not be reached."""


SIGN_IN_AGAIN = "Sign in to ChatGPT again in RECALL's provider settings."
