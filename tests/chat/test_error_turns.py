"""A failed reply is stored as an `error` turn that the model, compaction, search and copies never see."""

import tempfile
import unittest
from pathlib import Path

from src.agent import compaction
from src.agent.toolsets.sessions import render_chat_part
from src.core.sources.conversations import ConversationsSource, error_cards, group_errors
from src.service.mentions import chat_excerpt


class ErrorTurnTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = ConversationsSource(Path(directory.name))
        self.chat = self.source.create()
        self.source.append(self.chat, "user", "hello")
        self.error = self.source.append_error(self.chat, "rate_limited", "Too many requests")

    def test_error_turn_shape_and_window(self) -> None:
        self.assertEqual(self.error["error"], {"code": "rate_limited", "message": "Too many requests"})
        turns, window = self.source.window(self.chat)
        self.assertEqual([t["role"] for _, t in turns], ["user", "error"])
        self.assertEqual(window["total"], 1)  # an error is not a spoken message

    def test_dismiss_marker_is_append_only_and_hides_the_card(self) -> None:
        before = self.source._path(self.chat).read_bytes()
        self.assertEqual(len(self.source.undismissed_errors(self.chat)), 1)
        self.source.dismiss_errors(self.chat, [self.error["error_id"]])
        self.assertTrue(self.source._path(self.chat).read_bytes().startswith(before))
        self.assertEqual(self.source.undismissed_errors(self.chat), [])
        self.assertTrue(error_cards(self.source.load(self.chat))[0]["dismissed"])
        self.assertEqual([t["role"] for _, t in self.source.window(self.chat)[0]], ["user", "error"])  # still stored and listed

    def test_a_new_error_after_dismissal_shows_again(self) -> None:
        self.source.dismiss_errors(self.chat, [self.error["error_id"]])
        self.source.append_error(self.chat, "rate_limited", "Too many requests")
        self.assertEqual(len(self.source.undismissed_errors(self.chat)), 1)

    def test_group_collapses_repeats_by_code_with_a_count(self) -> None:
        self.source.append_error(self.chat, "rate_limited", "Too many requests")
        self.source.append_error(self.chat, None, "boom")
        groups = group_errors(self.source.undismissed_errors(self.chat))
        self.assertEqual([(g["error"]["code"], g["count"]) for g in groups], [("rate_limited", 2), (None, 1)])

    def test_excluded_from_model_compaction_copies_and_reading(self) -> None:
        turns = self.source.load(self.chat)
        self.source.dismiss_errors(self.chat, [self.error["error_id"]])
        turns = self.source.load(self.chat)
        self.assertNotIn("Too many requests", chat_excerpt(turns))
        self.assertEqual(compaction.covers_until(turns, 1), 0)
        self.assertNotIn("error", render_chat_part(self.chat, turns, 1, 10))
        self.assertEqual(self.source.last_assistant(self.chat), [])


if __name__ == "__main__":
    unittest.main()
