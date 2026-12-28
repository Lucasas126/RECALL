"""Errors of the ChatGPT subscription provider; all are `ProviderUnavailable` with an actionable message."""
from __future__ import annotations

from src.providers.provider import ProviderUnavailable


class ChatGPTSubscriptionError(ProviderUnavailable):
    """The ChatGPT backend could not serve the request."""


class NotSignedIn(ChatGPTSubscriptionError):
    """No usable ChatGPT sign-in: never signed in, or ChatGPT rejected the stored token (HTTP 401)."""

    code = "chatgpt_not_signed_in"
    user_template = "Your ChatGPT sign-in is missing or has expired. Sign in again in Settings > Providers."


class AccessDenied(ChatGPTSubscriptionError):
    """ChatGPT refused the request for this account or workspace (HTTP 403)."""

    code = "chatgpt_access_denied"
    user_template = "ChatGPT refused this account or model. Check that your plan includes it, or sign in again in Settings > Providers."


class UsageLimitReached(ChatGPTSubscriptionError):
    """The ChatGPT plan's usage limit (or the rate limit) is exhausted; waiting is the only fix."""

    code = "chatgpt_quota"
    user_template = "The ChatGPT plan's usage limit is reached. Wait for it to reset, or choose another model."


class ResponseFailed(ChatGPTSubscriptionError):
    """The response stream ended with `response.failed`, `response.incomplete` or an `error` event."""


class BackendUnreachable(ChatGPTSubscriptionError):
    """The ChatGPT backend could not be reached."""

    code = "chatgpt_unreachable"
    user_template = "ChatGPT could not be reached. Try again in a moment."


SIGN_IN_AGAIN = "Sign in to ChatGPT again in RECALL's provider settings."
