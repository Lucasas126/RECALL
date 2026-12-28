"""Provider log events are fixed structured records: no response, reasoning, payload, URL or error body."""
from __future__ import annotations

import io
import json
import logging
import unittest
from unittest.mock import patch

import httpx

from src.providers.chatgpt_subscription import ChatGPTSubscriptionProvider
from src.providers.ollama import OllamaProvider
from src.providers.openrouter import OpenRouterProvider
from src.providers.provider import safe_model
from src.utils.logevents import PROVIDER_EVENTS
from src.utils.logjson import JsonFormatter

CANARIES = ("CANARY-RESPONSE", "CANARY-REASONING", "CANARY-PROMPT", "CANARY-BODY", "canary.example.invalid", "CANARY-SECRET")
# the provider logger namespaces (component names without the "recall." prefix); only these get strict checks
PROVIDER_COMPONENTS = frozenset({
    "provider-ollama", "provider-openrouter", "provider-chatgpt-subscription", "provider-claude-subscription",
})
MESSAGES = [{"role": "user", "content": "CANARY-PROMPT"}]


class _Capture:
    def __enter__(self):
        self.stream = io.StringIO()
        self.handler = logging.StreamHandler(self.stream)
        self.handler.setFormatter(JsonFormatter("test-run"))
        self.logger = logging.getLogger("recall")
        self.old_level = self.logger.level
        self.logger.addHandler(self.handler)
        self.logger.setLevel(logging.DEBUG)
        return self

    def __exit__(self, *exc):
        self.logger.removeHandler(self.handler)
        self.logger.setLevel(self.old_level)

    @property
    def text(self) -> str:
        return self.stream.getvalue()

    def records(self) -> list[dict]:
        return [json.loads(line) for line in self.text.splitlines() if line]


class LogEventTests(unittest.TestCase):
    def assertSafe(self, capture: _Capture) -> list[dict]:
        """Canaries are scanned in every record; structure is checked only in provider-namespace records."""
        for canary in CANARIES:
            self.assertNotIn(canary, capture.text)
        records = [r for r in capture.records() if r["component"] in PROVIDER_COMPONENTS]
        self.assertTrue(records, "no provider log record was captured")
        for record in records:
            self.assertNotIn("args", record)
            self.assertNotIn("dropped_fields", record)
            self.assertIn(record["event"], PROVIDER_EVENTS)
            self.assertNotIn("\n", record["event"])
            self.assertEqual(record["event"], record["event"].strip())
        return records

    def test_unrelated_component_logs_do_not_affect_provider_checks(self):
        provider_logger = logging.getLogger("recall.provider-ollama")
        with _Capture() as cap:
            logging.getLogger("recall.memory").info("memory: %s", "unrelated formatted text")
            provider_logger.info("llm response")
        self.assertIn("args", cap.records()[0])
        self.assertEqual([r["event"] for r in self.assertSafe(cap)], ["llm response"])

    def test_malformed_free_text_gets_generic_fallback_without_leak(self):
        provider_logger = logging.getLogger("recall.provider-openrouter")
        with _Capture() as cap:
            provider_logger.info("llm response CANARY-RESPONSE %s", "CANARY-BODY")
            provider_logger.warning("request to https://canary.example.invalid failed: CANARY-SECRET")
        for canary in CANARIES:
            self.assertNotIn(canary, cap.text)
        records = cap.records()
        self.assertEqual([r["event"] for r in records], ["log.info", "log.warning"])
        self.assertEqual({r["component"] for r in records}, {"provider-openrouter"})
        with self.assertRaises(AssertionError):
            self.assertSafe(cap)

    def test_malformed_provider_record_fails(self):
        provider_logger = logging.getLogger("recall.provider-openrouter")
        for emit in (lambda: provider_logger.info("llm response %s", "formatted"),
                     lambda: provider_logger.info("llm\nresponse"),
                     lambda: provider_logger.info("llm response", extra={"not_allowed": 1})):
            with self.subTest(), _Capture() as cap:
                emit()
                with self.assertRaises(AssertionError):
                    self.assertSafe(cap)
        with _Capture() as cap:
            logging.getLogger("recall.memory").info("only unrelated")
            with self.assertRaises(AssertionError):
                self.assertSafe(cap)

    def status_error(self, status: int) -> httpx.HTTPStatusError:
        request = httpx.Request("POST", "https://canary.example.invalid/api")
        response = httpx.Response(status, text="CANARY-BODY", request=request)
        return httpx.HTTPStatusError("CANARY-SECRET", request=request, response=response)

    def test_safe_model_accepts_ids_and_rejects_paths_and_text(self):
        for good in ("llama3:8b", "vendor/model-name:free", "gpt-5.5"):
            self.assertEqual(safe_model(good), good)
        for bad in ("/etc/passwd", "../x", "a b", "C:\\models\\x", "x" * 200, "", None, 5):
            self.assertIsNone(safe_model(bad))

    def test_ollama_stream_logs_only_metadata(self):
        lines = ['{"message": {"thinking": "CANARY-REASONING"}}', '{"message": {"content": "CANARY-RESPONSE"}, "done": true}']
        with _Capture() as cap, patch("src.providers.ollama.stream_chat", lambda *a, **k: (line for line in lines)):
            list(OllamaProvider(base_url="http://canary.example.invalid").invoke(MESSAGES, "llama3", reasoning=True))
        records = self.assertSafe(cap)
        response = [r for r in records if r["event"] == "llm response"][0]
        self.assertEqual((response["provider"], response["model"]), ("ollama", "llama3"))
        self.assertIsInstance(response["duration_ms"], int)

    def test_ollama_sync_and_embeddings_log_only_metadata(self):
        data = {"message": {"thinking": "CANARY-REASONING", "content": "CANARY-RESPONSE"}, "embeddings": [[0.1]]}
        with _Capture() as cap, patch("src.providers.ollama.post_chat", lambda *a, **k: data):
            provider = OllamaProvider(base_url="http://canary.example.invalid")
            provider.invoke(MESSAGES, "llama3", stream=False)
            provider.invoke_embeddings(["CANARY-PROMPT"], "llama3", cancellation=object())
        self.assertSafe(cap)

    def test_ollama_failure_logs_type_and_status_not_body(self):
        def boom(*a, **k):
            raise self.status_error(500)

        with _Capture() as cap, patch("src.providers.ollama.post_chat", boom):
            with self.assertRaises(httpx.HTTPStatusError):
                OllamaProvider(base_url="http://canary.example.invalid").invoke(MESSAGES, "llama3", stream=False)
        failed = [r for r in self.assertSafe(cap) if r["event"] == "llm request failed"][0]
        self.assertEqual((failed["error_type"], failed["status_code"], failed["level"]), ("HTTPStatusError", 500, "ERROR"))

    def test_ollama_think_retry_event_is_fixed(self):
        calls = []

        def post(url, payload, **kwargs):
            calls.append(payload)
            if "think" in payload:
                request = httpx.Request("POST", url)
                raise httpx.HTTPStatusError("x", request=request, response=httpx.Response(400, text="does not support thinking", request=request))
            return {"message": {"content": "CANARY-RESPONSE"}}

        with _Capture() as cap, patch("src.providers.ollama.post_chat", post):
            result = OllamaProvider(base_url="http://canary.example.invalid").invoke(MESSAGES, "llama3", stream=False, reasoning=True)
        self.assertEqual(result["response"], "CANARY-RESPONSE")
        self.assertIn("llm retry without thinking", [r["event"] for r in self.assertSafe(cap)])

    def test_openrouter_stream_and_sync_log_only_metadata(self):
        chunk = {"choices": [{"delta": {"reasoning": "CANARY-REASONING", "content": "CANARY-RESPONSE"}}]}
        lines = ["data: " + json.dumps(chunk), "data: [DONE]"]
        sync = {"choices": [{"message": {"reasoning": "CANARY-REASONING", "content": "CANARY-RESPONSE"}}]}
        provider = OpenRouterProvider(api_key="CANARY-SECRET")
        with _Capture() as cap, patch("src.providers.openrouter.stream_chat", lambda *a, **k: (line for line in lines)), \
                patch("src.providers.openrouter.post_chat", lambda *a, **k: sync):
            list(provider.invoke(MESSAGES, "vendor/model:free"))
            provider.invoke(MESSAGES, "vendor/model:free", stream=False)
        records = self.assertSafe(cap)
        self.assertEqual({r["model"] for r in records}, {"vendor/model:free"})
        self.assertEqual([r["event"] for r in records].count("llm response"), 2)

    def test_openrouter_http_failure_keeps_user_error_but_logs_nothing_from_body(self):
        def boom(*a, **k):
            raise self.status_error(500)

        provider = OpenRouterProvider(api_key="CANARY-SECRET")
        with _Capture() as cap, patch("src.providers.openrouter.post_chat", boom):
            with self.assertRaises(RuntimeError) as ctx:
                provider.invoke(MESSAGES, "vendor/model", stream=False)
        self.assertIn("CANARY-BODY", str(ctx.exception))
        self.assertSafe(cap)

    def test_openrouter_stream_fallback_and_partial_failure_log_only_metadata(self):
        def broken(*a, **k):
            raise httpx.ConnectError("CANARY-SECRET https://canary.example.invalid")
            yield

        sync = {"choices": [{"message": {"content": "CANARY-RESPONSE"}}]}
        provider = OpenRouterProvider(api_key="CANARY-SECRET")
        with _Capture() as cap, patch("src.providers.openrouter.stream_chat", broken), \
                patch("src.providers.openrouter.post_chat", lambda *a, **k: sync):
            list(provider.invoke(MESSAGES, "vendor/model"))
        records = self.assertSafe(cap)
        self.assertIn("llm stream failed, retrying without streaming", [r["event"] for r in records])
        retry = [r for r in records if r["level"] == "WARNING"][0]
        self.assertEqual(retry["error_type"], "ConnectError")

        def partial(*a, **k):
            yield "data: " + json.dumps({"choices": [{"delta": {"content": "CANARY-RESPONSE"}}]})
            raise httpx.ReadError("CANARY-BODY")

        with _Capture() as cap, patch("src.providers.openrouter.stream_chat", partial):
            with self.assertRaises(httpx.ReadError):
                list(provider.invoke(MESSAGES, "vendor/model"))
        self.assertSafe(cap)

    def test_openrouter_embeddings_do_not_log_payload_or_response_text(self):
        class Response:
            status_code = 200
            text = "CANARY-BODY"

            def raise_for_status(self):
                pass

            def json(self):
                return {"data": [{"index": 0, "embedding": [0.1]}]}

        with _Capture() as cap, patch("src.providers.openrouter.post_json", lambda *a, **k: Response()):
            OpenRouterProvider(api_key="CANARY-SECRET").invoke_embeddings(["CANARY-PROMPT"], "vendor/embed")
        records = self.assertSafe(cap)
        self.assertEqual(records[0]["status_code"], 200)

    def test_openrouter_lookup_failures_do_not_log_exception_text(self):
        def boom(*a, **k):
            raise RuntimeError("CANARY-SECRET https://canary.example.invalid")

        provider = OpenRouterProvider(api_key="CANARY-SECRET")
        with _Capture() as cap, patch("src.providers.openrouter.requests.get", boom):
            self.assertIsNone(provider.reasoning_options("vendor/model"))
        self.assertSafe(cap)

    def test_chatgpt_stream_logs_only_metadata(self):
        events = [
            {"type": "response.reasoning_summary_text.delta", "delta": "CANARY-REASONING"},
            {"type": "response.output_text.delta", "delta": "CANARY-RESPONSE"},
            {"type": "response.completed", "response": {"output": [], "usage": {"input_tokens": 1, "output_tokens": 1}}},
        ]
        lines = ["data: " + json.dumps(event) for event in events]

        class Creds:
            def current(self):
                return type("T", (), {"access_token": "CANARY-SECRET", "account_id": "acct"})()

        provider = ChatGPTSubscriptionProvider(credentials=Creds(), base_url="https://canary.example.invalid/codex")
        with _Capture() as cap, patch("src.providers.chatgpt_subscription.provider.stream_chat", lambda *a, **k: (line for line in lines)):
            list(provider.invoke(MESSAGES, "chatgpt_subscription:gpt-5.5"))
        records = self.assertSafe(cap)
        self.assertEqual({r["provider"] for r in records}, {"chatgpt_subscription"})

    def test_claude_subscription_logs_only_metadata(self):
        import sys
        from pathlib import Path
        from src.providers.claude_subscription import ClaudeSubscriptionProvider

        fake = str(Path(__file__).resolve().parents[1] / "support" / "fake_claude.py")
        provider = ClaudeSubscriptionProvider(command=[sys.executable, fake, "--scenario", "thinking"], timeout_seconds=20)
        with _Capture() as cap:
            events = list(provider.invoke(MESSAGES, "claude_subscription:sonnet", reasoning=True))
        self.assertEqual(events[-1]["response"], "Done")
        records = self.assertSafe(cap)
        self.assertIn("llm response", [r["event"] for r in records])
        self.assertNotIn("Let me think", cap.text)

    def test_claude_reminder_and_request_events_carry_counts_only(self):
        from src.providers.claude_subscription import cache
        from src.providers.claude_subscription.admission import request_profile

        before = json.dumps({"messages": [{"role": "user", "content": "# userEmail CANARY-SECRET"}]}).encode()
        after = json.dumps({"messages": [{"role": "user", "content": "# userEmail CANARY-SECRET leaked"}]}).encode()
        with _Capture() as cap:
            cache.log_account_reminder(before, after)
        records = self.assertSafe(cap)
        self.assertTrue(all(set(r) <= {"ts", "level", "run", "component", "event", "provider", "count"} for r in records))
        self.assertEqual(request_profile(before)["messages"], 1)

if __name__ == "__main__":
    unittest.main()
