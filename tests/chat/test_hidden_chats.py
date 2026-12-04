"""Hidden chats: the marker, the listings, @mention chats born hidden, and indexing/search left as they were."""

from __future__ import annotations

import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.sources.registry import SourceRegistry
from tests.tasks import test_service_steering as steering

A = ("user-one", "agent-one")
B = ("user-one", "agent-two")


class HiddenMarkerTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = SourceRegistry.for_agent("u", "a", data_dir=Path(directory.name)).conversations()

    def test_marker_is_a_sidecar_set_cleared_and_in_the_summary(self) -> None:
        chat = self.source.create()
        self.assertFalse(self.source.is_hidden(chat))
        self.assertFalse(self.source.summary(chat)["hidden"])
        self.source.set_hidden(chat, True)
        self.assertTrue((self.source.root / f"{chat}.hidden.json").is_file())
        self.assertTrue(self.source.is_hidden(chat))
        self.assertEqual(self.source.hidden_chats(), {chat})
        self.assertTrue(self.source.summary(chat)["hidden"])
        self.assertEqual(self.source.chats(), [chat], "a hidden chat is still a chat of the source")
        self.source.set_hidden(chat, False)
        self.assertFalse(self.source.is_hidden(chat))

    def test_create_hidden_and_delete_removes_the_marker(self) -> None:
        chat = self.source.create(hidden=True)
        self.assertTrue(self.source.is_hidden(chat))
        self.source.delete_chat(chat)
        self.assertFalse(any(self.source.root.glob(f"{chat}*")))

    def test_unknown_chat_cannot_be_marked(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.source.set_hidden("20240101-000000-abcdef", True)

    def test_hidden_chat_stays_searchable_and_indexable(self) -> None:
        chat = self.source.create(hidden=True)
        self.source.append(chat, "user", "needle in a hidden chat")
        self.assertIn(f"{chat}.jsonl", self.source.walk({"jsonl"}))
        self.assertNotIn(chat, self.source.disposable_chats() | self.source.task_chats())
        self.assertIn(chat, self.source.chats(include_internal=True))


class HiddenListingTests(steering.SteeringFixture):
    def _mention_chat(self) -> str:
        list(self._send("@agent-two hello"))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            copied = [t for t in self.sources[A].load(self.chat) if t.get("mention_reply")]
            if copied:
                return copied[-1]["mention_reply"]["chat_id"]
            time.sleep(0.02)
        self.fail("the mention reply was not copied")

    def test_mention_chat_is_born_hidden_and_a_direct_chat_is_not(self) -> None:
        mention = self._mention_chat()
        self.assertTrue(self.sources[B].is_hidden(mention))
        direct = self.service.create_chat("user-one", "agent-two")["id"]
        self.assertFalse(self.sources[B].is_hidden(direct))
        self.assertFalse(self.service.create_chat("user-one", "agent-one")["hidden"])

    def test_listings_exclude_hidden_unless_asked_and_mark_them(self) -> None:
        mention = self._mention_chat()
        direct = self.service.create_chat("user-one", "agent-two")["id"]
        self.sources[B].append(direct, "user", "hi")
        plain = [c["id"] for c in self.service.list_chats("user-one", "agent-two", keep=direct)]
        self.assertEqual(plain, [direct])
        every = {c["id"]: c for c in self.service.list_chats("user-one", "agent-two", keep=direct, include_hidden=True)}
        self.assertEqual(set(every), {direct, mention})
        self.assertTrue(every[mention]["hidden"])
        self.assertFalse(every[direct]["hidden"])
        self.assertNotIn(mention, [c["id"] for c in self.service.list_all_chats("user-one")])
        self.assertIn(mention, [c["id"] for c in self.service.list_all_chats("user-one", include_hidden=True)])

    def test_limited_listing_cuts_to_the_newest_but_keeps_unread_and_the_open_chat(self) -> None:
        # each chat gets its message before the next is created: an empty chat is pruned at once, with no grace
        first = self.service.create_chat("user-one", "agent-one")["id"]
        self.sources[A].append(first, "user", "hi")
        second = self.service.create_chat("user-one", "agent-two")["id"]
        self.sources[B].append(second, "user", "hi")
        third = self.service.create_chat("user-one", "agent-two")["id"]
        self.sources[B].append(third, "user", "hi")
        everything, total = self.service.list_all_chats_page("user-one", keep=third)
        self.assertEqual(total, len(everything))
        ids = [c["id"] for c in everything]
        page, total = self.service.list_all_chats_page("user-one", keep=third, limit=1)
        self.assertEqual((total, [c["id"] for c in page]), (len(ids), ids[:1] if ids[0] == third else [ids[0], third]))
        self.sources[A].set_unread(first, True)
        page, _ = self.service.list_all_chats_page("user-one", keep=third, limit=1)
        self.assertIn(first, [c["id"] for c in page])
        full, total = self.service.list_all_chats_page("user-one", limit=50)
        self.assertEqual(len(full), total)

    def test_a_message_sent_directly_into_a_hidden_chat_keeps_it_hidden_and_reachable(self) -> None:
        mention = self._mention_chat()
        list(self.service.send("user-one", "agent-two", mention, "direct follow-up", stream=True))
        self.assertTrue(self.sources[B].is_hidden(mention))
        self.assertIn(mention, [c["id"] for c in self.service.list_chats("user-one", "agent-two", include_hidden=True)])
        self.service.get_chat("user-one", "agent-two", mention)  # reachable by id

    def test_latest_chat_still_counts_hidden_chats(self) -> None:
        mention = self._mention_chat()
        self.sources[B].set_hidden(mention, True)
        latest = self.service.latest_chat("user-one", origin="mention")
        self.assertEqual(latest["id"], mention)

    def test_a_mention_chat_says_where_it_comes_from_and_can_be_shown_in_the_lists(self) -> None:
        mention = self._mention_chat()
        chat = self.service.get_chat("user-one", "agent-two", mention)["chat"]
        link = chat["linked_from"]
        self.assertEqual((link["agent_id"], link["chat_id"], link["exists"]), ("agent-one", self.chat, True))
        shown = self.service.set_chat_hidden("user-one", "agent-two", mention, False)
        self.assertFalse(shown["hidden"])
        self.assertEqual(shown["linked_from"]["chat_id"], self.chat, "the link stays after the chat becomes visible")
        self.assertIn(mention, [c["id"] for c in self.service.list_chats("user-one", "agent-two")])
        hidden_again = self.service.set_chat_hidden("user-one", "agent-two", mention, True)
        self.assertTrue(hidden_again["hidden"])

    def test_a_mention_from_the_same_chat_still_uses_the_chat_after_it_became_visible(self) -> None:
        mention = self._mention_chat()
        self.service.set_chat_hidden("user-one", "agent-two", mention, False)
        self.assertEqual(self.sources[B].find_by_mention("agent-one", self.chat), mention)

    def test_the_link_says_when_the_origin_chat_is_gone(self) -> None:
        mention = self._mention_chat()
        self.service.delete_chat("user-one", "agent-one", self.chat)
        link = self.service.get_chat("user-one", "agent-two", mention)["chat"]["linked_from"]
        self.assertFalse(link["exists"])
        self.assertEqual(link["agent_id"], "agent-one")

    def test_an_ordinary_chat_has_no_link(self) -> None:
        direct = self.service.create_chat("user-one", "agent-two")["id"]
        self.assertNotIn("linked_from", self.service.get_chat("user-one", "agent-two", direct)["chat"])
        self.assertIsNone(self.sources[B].mention_source(direct))


if __name__ == "__main__":
    unittest.main()
