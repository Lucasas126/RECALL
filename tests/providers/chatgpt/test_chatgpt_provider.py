from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

from src.providers.cancellation import CancellationToken, GenerationCancelled
from src.providers.chatgpt_subscription import (
    AccessDenied, NotSignedIn, ResponseFailed, UsageLimitReached, ChatGPTSubscriptionProvider,
)
from src.providers.provider import ProviderUnavailable


def sse(*events: dict) -> bytes:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


class Handler(BaseHTTPRequestHandler):
    status = 200
    body = b""
    seen: list = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        type(self).seen.append((self.path, dict(self.headers), json.loads(self.rfile.read(length))))
        self.send_response(type(self).status)
        self.send_header("Content-Type", "text/event-stream" if self.status == 200 else "application/json")
        self.end_headers()
        self.wfile.write(type(self).body)

    def log_message(self, *args):
        pass


class Creds:
    def current(self):
        return SimpleNamespace(access_token="fake-token", account_id="acct-1")


class ProviderTests(unittest.TestCase):
    def setUp(self):
        Handler.seen = []
        Handler.status = 200
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.provider = ChatGPTSubscriptionProvider(credentials=Creds(), base_url=f"http://127.0.0.1:{self.server.server_port}/codex", timeout_seconds=5)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def run_chat(self, body, status=200, **kwargs):
        Handler.body, Handler.status = body, status
        return list(self.provider.invoke([{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}], "chatgpt_subscription:gpt-5.5", **kwargs))

    def test_streaming_events(self):
        events = self.run_chat(sse(
            {"type": "response.reasoning_summary_text.delta", "delta": "think"},
            {"type": "response.output_text.delta", "delta": "Hel"},
            {"type": "response.output_text.delta", "delta": "lo"},
            {"type": "response.output_item.done", "item": {"type": "function_call", "call_id": "c1", "name": "f", "arguments": "{\"a\":1}"}},
            {"type": "response.completed", "response": {"usage": {"input_tokens": 3, "output_tokens": 4, "total_tokens": 7}}},
        ), reasoning=True, tools=[{"type": "function", "function": {"name": "f", "parameters": {}}}])
        self.assertEqual(events[:3], [("reasoning", "think"), ("content", "Hel"), ("content", "lo")])
        final = events[-1]
        self.assertEqual(final["response"], "Hello")
        self.assertEqual(final["reasoning"], "think")
        self.assertEqual(final["tool_calls"], [{"id": "c1", "name": "f", "arguments": "{\"a\":1}"}])
        self.assertEqual(final["usage"]["total_tokens"], 7)
        path, headers, payload = Handler.seen[0]
        self.assertEqual(path, "/codex/responses")
        self.assertEqual(headers["Authorization"], "Bearer fake-token")
        self.assertEqual(headers["ChatGPT-Account-ID"], "acct-1")
        self.assertEqual(payload["model"], "gpt-5.5")
        self.assertIs(payload["store"], False)
        self.assertIs(payload["stream"], True)
        self.assertEqual(payload["input"][0]["content"][0]["text"], "sys")

    def test_completed_summary_fallback_is_independent_of_answer_streaming(self):
        output = [{"type": "reasoning", "encrypted_content": "opaque-payload", "summary": [
            {"type": "summary_text", "text": "**First**"},
            {"type": "reasoning_text", "text": "not-public"},
            {"type": "summary_text", "text": "Second"},
        ]}]
        for stream in (True, False):
            with self.subTest(stream=stream):
                Handler.body = sse(
                    {"type": "response.output_text.delta", "delta": "Answer"},
                    {"type": "response.completed", "response": {"output": output}},
                )
                result = self.provider.invoke([], "gpt-5.5", stream=stream, reasoning=True)
                if stream:
                    events = list(result)
                    self.assertEqual([e for e in events if isinstance(e, tuple)], [
                        ("content", "Answer"), ("reasoning", "**First**\n\nSecond"),
                    ])
                    result = events[-1]
                self.assertEqual(result["reasoning"], "**First**\n\nSecond")
                self.assertEqual(Handler.seen[-1][2]["reasoning"]["summary"], "auto")

    def test_completed_summary_does_not_duplicate_streamed_summary(self):
        events = self.run_chat(sse(
            {"type": "response.reasoning_summary_text.delta", "delta": "Summary"},
            {"type": "response.completed", "response": {"output": [
                {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Summary"}]},
            ]}},
        ), reasoning=True)
        self.assertEqual(events[:-1], [("reasoning", "Summary")])
        self.assertEqual(events[-1]["reasoning"], "Summary")

    def test_whitespace_delta_is_not_an_actual_streamed_summary(self):
        events = self.run_chat(sse(
            {"type": "response.reasoning_summary_text.delta", "delta": "  "},
            {"type": "response.completed", "response": {"output": [
                {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Summary"}]},
            ]}},
        ), reasoning=True)
        self.assertEqual(events[-1]["reasoning"], "Summary")
        self.assertEqual(events[-2], ("reasoning", "Summary"))

    def test_encrypted_or_raw_reasoning_is_never_a_summary(self):
        events = self.run_chat(sse({"type": "response.completed", "response": {"output": [
            {"type": "reasoning", "encrypted_content": "opaque-payload", "text": "not-public",
             "summary": [{"type": "reasoning_text", "text": "not-public"}]},
        ]}}), reasoning=True)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[-1]["reasoning"], "")

    def test_same_conversation_shares_prefix_and_cache_key(self):
        done = sse({"type": "response.completed", "response": {"output": []}})
        turn1 = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]
        turn2 = [*turn1, {"role": "assistant", "content": "hello"}, {"role": "user", "content": "more"}]
        other = [{"role": "system", "content": "sys"}, {"role": "user", "content": "different start"}]
        for messages in (turn1, turn2, other):
            Handler.body, Handler.status = done, 200
            list(self.provider.invoke(messages, "chatgpt_subscription:gpt-5.5"))
        (_, h1, p1), (_, h2, p2), (_, h3, p3) = Handler.seen
        self.assertTrue(p1["prompt_cache_key"])
        self.assertEqual(p1["prompt_cache_key"], p2["prompt_cache_key"])
        self.assertNotEqual(p1["prompt_cache_key"], p3["prompt_cache_key"])
        self.assertEqual(p2["input"][: len(p1["input"])], p1["input"])
        self.assertEqual(p1["instructions"], p2["instructions"])
        self.assertEqual(h1.get("session-id"), p1["prompt_cache_key"])
        self.assertEqual(h2.get("session-id"), h1.get("session-id"))
        self.assertEqual(h1.get("x-client-request-id"), p1["prompt_cache_key"])

    def test_cached_tokens_are_reported(self):
        usage = {"input_tokens": 100, "output_tokens": 5, "input_tokens_details": {"cached_tokens": 80}}
        out = self.run_chat(sse({"type": "response.completed", "response": {"output": [], "usage": usage}}))
        self.assertEqual(out[-1]["usage"]["prompt_tokens_details"], {"cached_tokens": 80})

    def test_non_stream_returns_final(self):
        Handler.body = sse({"type": "response.output_text.delta", "delta": "x"}, {"type": "response.completed", "response": {}})
        final = self.provider.invoke([{"role": "user", "content": "hi"}], "gpt-5.5", stream=False)
        self.assertEqual(final["response"], "x")

    def test_http_errors(self):
        for status, exc in ((401, NotSignedIn), (403, AccessDenied), (429, UsageLimitReached)):
            with self.subTest(status=status):
                with self.assertRaises(exc) as ctx:
                    self.run_chat(b'{"error": {"message": "no"}}', status)
                self.assertIsInstance(ctx.exception, ProviderUnavailable)

    def test_failed_and_incomplete(self):
        from src.providers.reply_retry import TransientReplyError

        with self.assertRaises(TransientReplyError):
            self.run_chat(sse({"type": "response.failed", "response": {"error": {"code": "server_error", "message": "boom"}}}))
        with self.assertRaises(ResponseFailed) as ctx:
            self.run_chat(sse({"type": "response.incomplete", "response": {"incomplete_details": {"reason": "max_output_tokens"}}}))
        self.assertIn("max_output_tokens", str(ctx.exception))
        with self.assertRaises(UsageLimitReached):
            self.run_chat(sse({"type": "response.failed", "response": {"error": {"code": "usage_limit_reached"}}}))

    def test_truncated_stream(self):
        with self.assertRaises(ResponseFailed):
            self.run_chat(sse({"type": "response.output_text.delta", "delta": "x"}))

    def test_cancelled_before_start(self):
        token = CancellationToken()
        token.cancel()
        Handler.body = sse({"type": "response.completed", "response": {}})
        with self.assertRaises(GenerationCancelled):
            list(self.provider.invoke([{"role": "user", "content": "hi"}], "gpt-5.5", cancellation=token))

    def test_embeddings_refused(self):
        with self.assertRaises(ProviderUnavailable):
            self.provider.invoke_embeddings(["a"], "m")


if __name__ == "__main__":
    unittest.main()
