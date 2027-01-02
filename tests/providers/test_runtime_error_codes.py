from __future__ import annotations

import unittest

from src.providers.chatgpt_subscription.errors import (
    AccessDenied, BackendUnreachable, ChatGPTSubscriptionError, NotSignedIn, ResponseFailed, UsageLimitReached,
)
from src.providers.chatgpt_subscription.store import ChatGPTUnavailable
from src.providers.claude_subscription import native
from src.providers.claude_subscription.native import (
    ClaudeCodeLoggedOut, ClaudeCodeMissing, ClaudeCodeTooOld, ClaudeSubscriptionError,
)
from src.providers.ollama import OllamaUnavailable
from src.providers.openrouter import OpenRouterRateLimited
from src.providers.provider import ProviderUnavailable
from src.utils.i18n import error_code, error_message

RAW = "RAW-DETAIL upstream said token invalid; stderr: boom"

CASES = [
    (ClaudeCodeLoggedOut(RAW), "claude_not_logged_in", "sesión de Claude"),
    (ClaudeCodeMissing(RAW), "claude_not_installed", "no está instalado"),
    (ClaudeCodeTooOld(RAW), "claude_too_old", "demasiado antiguo"),
    (ClaudeSubscriptionError(RAW, **native.PLAN_LIMIT), "rate_limited", "límite"),
    (NotSignedIn(RAW), "chatgpt_not_signed_in", "sesión de ChatGPT"),
    (AccessDenied(RAW), "chatgpt_access_denied", "rechazó"),
    (UsageLimitReached(RAW), "chatgpt_quota", "límite de uso"),
    (BackendUnreachable(RAW), "chatgpt_unreachable", "No se pudo contactar"),
    (ChatGPTUnavailable(RAW, code="chatgpt_not_signed_in"), "chatgpt_not_signed_in", "sesión de ChatGPT"),
    (ChatGPTUnavailable(RAW, code="chatgpt_quota"), "chatgpt_quota", "límite de uso"),
    (ChatGPTUnavailable(RAW, code="chatgpt_unreachable"), "chatgpt_unreachable", "No se pudo contactar"),
    (OllamaUnavailable(RAW), "provider_unreachable", "no responde"),
    (ProviderUnavailable(RAW, code="missing_api_key", user_template=(
        "The API key of this model's provider is not set on the server. Set it and restart RECALL, or choose another model.")),
     "missing_api_key", "clave de API"),
]


class RuntimeErrorCodeTests(unittest.TestCase):
    def test_each_provider_error_has_a_code_and_a_localized_message_without_the_raw_detail(self) -> None:
        for exc, code, spanish in CASES:
            with self.subTest(type(exc).__name__, code=code):
                self.assertEqual(error_code(exc), code)
                self.assertIn(spanish, error_message("es", exc))
                self.assertNotIn("RAW-DETAIL", error_message("es", exc))
                english = error_message("en", exc)
                self.assertNotIn("RAW-DETAIL", english)
                self.assertNotEqual(english, error_message("es", exc))
                self.assertIn("RAW-DETAIL", str(exc))  # the technical detail stays on the exception for the log

    def test_errors_without_a_code_keep_their_text(self) -> None:
        for exc in (ClaudeSubscriptionError(RAW), ChatGPTSubscriptionError(RAW), ResponseFailed(RAW), ProviderUnavailable(RAW)):
            with self.subTest(type(exc).__name__):
                self.assertIsNone(error_code(exc))
                self.assertEqual(error_message("es", exc), RAW)

    def test_openrouter_rate_limit_is_unchanged(self) -> None:
        exc = OpenRouterRateLimited("The model's provider is temporarily rate-limited{suffix}: {detail} Retry shortly or choose another model.",
                                    suffix="", detail="x")
        self.assertEqual(error_code(exc), "rate_limited")

    def test_claude_answer_failures_are_classified(self) -> None:
        from collections import deque
        from types import SimpleNamespace
        from src.providers.claude_subscription.provider import ClaudeSubscriptionProvider as P
        admission = SimpleNamespace(used=True, status=429, capture=SimpleNamespace(complete=False), failure=None, connection_failed=False, error_text=lambda: "slow down")
        with self.assertRaises(ClaudeSubscriptionError) as caught:
            P._answer(admission, [], None, None, None, deque())
        self.assertEqual(error_code(caught.exception), "rate_limited")
        admission.status = 401
        with self.assertRaises(ClaudeCodeLoggedOut) as caught:
            P._answer(admission, [], None, None, None, deque())
        self.assertEqual(error_code(caught.exception), "claude_not_logged_in")

    def test_retry_classification_is_limited_to_transient_provider_failures(self) -> None:
        import httpx
        from src.providers.reply_retry import retryable_model_error

        request = httpx.Request("POST", "https://example.invalid")
        for status in (400, 401, 403, 404, 408, 429, 500, 503):
            with self.subTest(status=status):
                exc = httpx.HTTPStatusError("example", request=request, response=httpx.Response(status))
                self.assertEqual(retryable_model_error(exc), status in (408, 429, 500, 503))
        self.assertTrue(retryable_model_error(httpx.ReadTimeout("example")))
        self.assertTrue(retryable_model_error(httpx.ConnectError("example")))
        self.assertFalse(retryable_model_error(RuntimeError("429 or timeout")))


if __name__ == "__main__":
    unittest.main()
