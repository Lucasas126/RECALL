"""Service rules for stored reply errors: dismissal at the next message, background cards wait for a view."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.core.sources.conversations import ConversationsSource
from src.service.chat import ChatService
from src.utils.i18n import UserMessageError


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
        self.assertEqual(self.service.dismiss_chat_errors("user-a", "nova", self.chat, [error_id, "bogus"]), {"dismissed": 1})
        self.assertEqual(self.source.undismissed_errors(self.chat), [])


if __name__ == "__main__":
    unittest.main()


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
