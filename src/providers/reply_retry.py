"""Classify transient failures at the chat model-call boundary, never by message text."""

import httpx

from src.utils.i18n import CodedError, error_code


class TransientReplyError(CodedError, RuntimeError):
    code = "provider_temporary_failure"
    user_template = "The model provider could not complete the request. Try again or choose another model."


def retryable_model_error(exc: Exception) -> bool:
    if error_code(exc) in {"rate_limited", "chatgpt_quota", "chatgpt_unreachable", "provider_unreachable"}:
        return True
    if isinstance(exc, (TransientReplyError, httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and transient_status(exc.response.status_code)


def transient_status(status: int) -> bool:
    return status in (408, 429) or 500 <= status < 600
