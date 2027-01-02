"""Service rules for stored reply errors: dismissal at the next message, background cards wait for a view."""

import tempfile
from threading import Event
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.core.sources.conversations import ConversationsSource
from src.providers.chatgpt_subscription.errors import UsageLimitReached
from src.service.chat import ChatService, ReplyRetryUnavailable, RetryableReplyError, _AgentSlot
from src.utils.i18n import UserMessageError
from tests.tasks.test_service_steering import SteeringFixture


class ErrorRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = ConversationsSource(Path(directory.name))
        self.chat = self.source.create()
        self.service = ChatService.__new__(ChatService)  # only the pure error rules are exercised
        self.service._conversations = lambda user, agent: self.source
        self.service.language = lambda user: "en"
        self.service.changes = MagicMock()

    def fail(self, **run) -> None:
        values = dict(chat_id=self.chat, queue_ids=[], source=None, channel="web") | run
        exc = UserMessageError("Provider down", code="provider_down")
        self.service._store_reply_error("user-a", "nova", SimpleNamespace(**values), exc)

    def test_failure_is_stored_with_code_and_message(self) -> None:
        self.fail()
        (card,) = self.source.undismissed_errors(self.chat)
        self.assertEqual(card["error"], {"code": "provider_down", "message": "Provider down"})
        self.assertNotIn("background", card)

    def test_next_message_hides_a_foreground_error_and_a_new_failure_shows_again(self) -> None:
        self.fail()
        self.service._dismiss_seen_errors(self.source, self.chat)
        self.assertEqual(self.source.undismissed_errors(self.chat), [])
        self.fail()
        self.assertEqual(len(self.source.undismissed_errors(self.chat)), 1)

    def test_background_error_survives_messages_until_the_chat_is_viewed(self) -> None:
        self.fail(source="task")
        self.source.set_unread(self.chat, True)
        self.service._dismiss_seen_errors(self.source, self.chat)
        self.assertEqual(len(self.source.undismissed_errors(self.chat)), 1)
        self.source.set_unread(self.chat, False)  # the chat was opened
        self.assertEqual(len(self.source.undismissed_errors(self.chat)), 1)  # opening alone does not hide it
        self.service._dismiss_seen_errors(self.source, self.chat)  # the next message does
        self.assertEqual(self.source.undismissed_errors(self.chat), [])

    def test_background_detection(self) -> None:
        for run, expected in (({}, False), ({"queue_ids": ["q"]}, True), ({"source": "task"}, True), ({"channel": "telegram"}, True)):
            values = dict(queue_ids=[], source=None, channel="web") | run
            self.assertEqual(ChatService._is_background(SimpleNamespace(**values)), expected)

    def test_manual_dismiss_only_touches_known_ids(self) -> None:
        self.fail()
        error_id = self.source.undismissed_errors(self.chat)[0]["error_id"]
        self.service._owned_agent = lambda *a: None
        self.service._require_chat = lambda *a: None
        self.service._slot = lambda *_: _AgentSlot()
        self.assertEqual(self.service.dismiss_chat_errors("user-a", "nova", self.chat, [error_id, "bogus"]), {"dismissed": 1})
        self.assertEqual(self.source.undismissed_errors(self.chat), [])


class GetChatTests(unittest.TestCase):
    def test_dismissed_state_is_computed_from_markers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = ConversationsSource(Path(directory))
            chat = source.create()
            source.append(chat, "user", "hi")
            first = source.append_error(chat, "a", "one")
            source.append_error(chat, "b", "two")
            source.dismiss_errors(chat, [first["error_id"]])
            hidden = ChatService._dismissed_errors(source, chat)
            self.assertEqual(hidden, {first["error_id"]})


class ReplyRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        ErrorRulesTests.setUp(self)

        self.slot = _AgentSlot()
        self.agent = SimpleNamespace(can_retry_reply=True)
        self.slot.agents[self.chat] = self.agent
        self.slot.fingerprints[self.chat] = "config"
        self.service._slot = lambda *_: self.slot
        self.service._runtime_fingerprint = lambda *_: "config"
        self.service._mention_run = lambda *_: None
        self.service.agent_owner = lambda *_: "user-a"
        self.service._enqueue = MagicMock(side_effect=lambda *_args, **_kwargs: self.slot.retries.pop(self.chat))
        self.service._events = MagicMock(return_value=iter(()))
        self.service._require_chat = ChatService._require_chat
        self.card = self.source.append_error(self.chat, "chatgpt_quota", "wait")
        self.error_id = self.card["error_id"]
        self.service._remember_retry(self.slot, self.chat, self.source, self.error_id, "user-a")

    def test_only_the_original_author_can_consume_the_failure_once(self) -> None:
        with self.assertRaises(ReplyRetryUnavailable):
            self.service.retry_reply("user-a", "nova", self.chat, self.error_id, requester="user-b")
        self.service.retry_reply("user-a", "nova", self.chat, self.error_id, requester="user-a")
        self.service._enqueue.assert_called_once()
        run = self.service._enqueue.call_args.args[-1]
        self.assertEqual(run.retry.error_id, self.error_id)
        self.assertFalse(self.service._enqueue.call_args.kwargs["steer"])
        with self.assertRaises(ReplyRetryUnavailable):
            self.service.retry_reply("user-a", "nova", self.chat, self.error_id, requester="user-a")

    def test_newer_turn_invalidates_the_failure(self) -> None:
        self.source.append(self.chat, "user", "newer turn")
        with self.assertRaises(ReplyRetryUnavailable):
            self.service.retry_reply("user-a", "nova", self.chat, self.error_id, requester="user-a")
        self.service._enqueue.assert_not_called()

    def test_dismissal_invalidates_same_id(self) -> None:
        self.service._owned_agent = lambda *_: None
        self.service.dismiss_chat_errors("user-a", "nova", self.chat, [self.error_id])
        with self.assertRaises(ReplyRetryUnavailable):
            self.service.retry_reply("user-a", "nova", self.chat, self.error_id, requester="user-a")
        self.service._enqueue.assert_not_called()


class ReplyRetryIntegrationTests(SteeringFixture):
    owner, agent_id = "user-one", "agent-one"

    def test_failed_call_retries_with_selected_model_and_replaces_the_error(self) -> None:
        provider = self.providers[self.owner, self.agent_id]
        models = []

        def respond(context, model, **kwargs):
            models.append(model)
            self.assertEqual(sum(m["role"] == "user" for m in context), 1)
            if len(models) < 3:
                yield "content", "discarded fragment"
                raise UsageLimitReached("temporary limit")
            yield "content", "finished answer"

        provider.invoke.side_effect = respond
        with self.assertRaises(RetryableReplyError) as first:
            list(self.service.send(self.owner, self.agent_id, self.chat, "example", channel="web", stream=True, retry_errors=True))
        first_id = first.exception.error_id
        self.assertIsInstance(first.exception.__cause__, UsageLimitReached)
        chat = self.service.get_chat(self.owner, self.agent_id, self.chat, requester=self.owner)
        self.assertTrue(chat["messages"][-1]["retryable"])
        other = self.service.get_chat(self.owner, self.agent_id, self.chat, requester="user-two")
        self.assertNotIn("retryable", other["messages"][-1])

        with patch.object(self.service, "_check_model", return_value="next-model"):
            self.service.set_chat_model(self.owner, self.agent_id, self.chat, "next-model")
        with self.assertRaises(UsageLimitReached):
            list(self.service.retry_reply(self.owner, self.agent_id, self.chat, first_id, requester=self.owner))
        current = self.service.get_chat(self.owner, self.agent_id, self.chat, requester=self.owner)["messages"][-1]
        self.assertTrue(current["retryable"])
        second_id = current["error_id"]
        self.assertNotEqual(second_id, first_id)
        source = self.sources[self.owner, self.agent_id]
        self.assertEqual([card["error_id"] for card in source.undismissed_errors(self.chat)], [second_id])
        with self.assertRaises(ReplyRetryUnavailable):
            self.service.retry_reply(self.owner, self.agent_id, self.chat, first_id, requester=self.owner)
        events = list(self.service.retry_reply(self.owner, self.agent_id, self.chat, second_id, requester=self.owner))
        self.assertEqual([event.text for event in events if event.kind == "text"], ["finished answer"])
        self.assertNotEqual(models[0], "next-model")
        self.assertEqual(models[1:], ["next-model", "next-model"])
        self.assertEqual(source.undismissed_errors(self.chat), [])
        turns = source.load(self.chat)
        self.assertEqual(sum(turn["role"] == "user" for turn in turns), 1)
        self.assertNotIn("discarded fragment", str(turns))

    def test_error_store_failure_does_not_hide_the_original_provider_error(self) -> None:
        provider = self.providers[self.owner, self.agent_id]
        provider.invoke.side_effect = UsageLimitReached("temporary limit")
        source = self.sources[self.owner, self.agent_id]
        with patch.object(source, "append_error", side_effect=OSError("storage unavailable")):
            with self.assertLogs("recall.service", level="WARNING") as logs:
                with self.assertRaises(UsageLimitReached):
                    list(self.service.send(self.owner, self.agent_id, self.chat, "example", channel="web", retry_errors=True))
        self.assertIn("service.reply.error_store_failed", [record.getMessage() for record in logs.records])
        self.assertEqual(source.undismissed_errors(self.chat), [])

    def test_retry_claim_is_exclusive_while_running_and_a_new_send_steers_it(self) -> None:
        started, release = Event(), Event()
        self.addCleanup(release.set)
        provider = self.providers[self.owner, self.agent_id]
        normal = provider.invoke.side_effect
        provider.invoke.side_effect = UsageLimitReached("temporary limit")
        with self.assertRaises(UsageLimitReached):
            list(self.service.send(self.owner, self.agent_id, self.chat, "example", channel="web", stream=True))
        error_id = self.sources[self.owner, self.agent_id].undismissed_errors(self.chat)[0]["error_id"]

        def respond(context, model, *, cancellation, **kwargs):
            if "replacement" in str(context[-1]["content"]):
                yield from normal(context, model, cancellation=cancellation, **kwargs)
                return
            started.set()
            self.assertTrue(release.wait(3))
            cancellation.raise_if_cancelled()
            yield "content", "should not finish"

        provider.invoke.side_effect = respond
        retry = self.service.retry_reply(self.owner, self.agent_id, self.chat, error_id, requester=self.owner)
        self.assertTrue(started.wait(2))
        with self.assertRaises(ReplyRetryUnavailable):
            self.service.retry_reply(self.owner, self.agent_id, self.chat, error_id, requester=self.owner)
        replacement = self.service.send(self.owner, self.agent_id, self.chat, "replacement", channel="web", stream=True)
        release.set()
        events = list(retry)
        self.assertEqual([(event.kind, event.data["reason"]) for event in events], [("interrupted", "replaced")])
        self.assertIn("Answer: replacement", [event.text for event in replacement])
        self.assertEqual(self.sources[self.owner, self.agent_id].undismissed_errors(self.chat), [])
