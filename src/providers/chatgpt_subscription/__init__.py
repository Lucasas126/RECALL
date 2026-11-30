"""Experimental ChatGPT subscription provider: ChatGPT Plus/Pro through the Codex backend's Responses API."""
from __future__ import annotations

from src.config.models import ChatGPTSubscriptionConfig
from src.providers.chatgpt_subscription.credentials import credentials_source
from src.providers.chatgpt_subscription.errors import (
    AccessDenied, BackendUnreachable, ChatGPTSubscriptionError, NotSignedIn, ResponseFailed, UsageLimitReached,
)
from src.providers.chatgpt_subscription.provider import ChatGPTSubscriptionProvider

__all__ = [
    "AccessDenied", "BackendUnreachable", "ChatGPTSubscriptionError", "ChatGPTSubscriptionProvider", "NotSignedIn",
    "ResponseFailed", "UsageLimitReached", "chatgpt_subscription_provider",
]


def chatgpt_subscription_provider(
    settings: ChatGPTSubscriptionConfig, *, user_id: str | None, purpose: str = "this model", credentials=None,
) -> ChatGPTSubscriptionProvider:
    """The provider for one user's ChatGPT sign-in.

    `credentials` (an object with `current()`) overrides the stored sign-in, for tests and callers that already
    hold one. Raises `NotSignedIn` (a `ProviderUnavailable`) when the user has no sign-in.
    """
    source = credentials if credentials is not None else credentials_source(user_id)
    if source is None:
        raise NotSignedIn(
            f"provider not available: ChatGPT subscription: you are not signed in to ChatGPT (needed by {purpose}). "
            "Sign in in RECALL's provider settings, or choose another model."
        )
    return ChatGPTSubscriptionProvider(credentials=source, timeout_seconds=settings.timeout_seconds)
