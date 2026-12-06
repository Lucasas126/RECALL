from __future__ import annotations

import os
from unittest.mock import patch

from src.core.sources import conversations as conv
from tests.tasks import test_service_steering as steering


class ChatListPageTests(steering.SteeringFixture):
    """A list with a `limit` summarises only that page (plus chats needing attention) and keeps housekeeping off the hot path."""

    def setUp(self) -> None:
        super().setUp()
        self.source = self.sources[("user-one", "agent-one")]
        for old in self.source.chats():
            self.source.delete_chat(old)  # the fixture's own empty chat
        self.ids = []
        for index in range(8):
            chat = self.source.create()
            self.source.append(chat, "user", f"hello {index}", ts=f"2026-11-0{index + 1}T10:00:00+00:00")
            os.utime(self.source.resolve(f"{chat}.jsonl"), (1_000_000 + index, 1_000_000 + index))
            self.ids.append(chat)  # oldest first

    def test_only_the_requested_page_is_summarised(self) -> None:
        with patch.object(conv.ConversationsSource, "summary", autospec=True, side_effect=conv.ConversationsSource.summary) as summary:
            chats, total = self.service.list_chats_page("user-one", "agent-one", limit=3)
        self.assertEqual([c["id"] for c in chats], list(reversed(self.ids))[:3])
        self.assertEqual(total, 8)
        self.assertEqual(summary.call_count, 3)

    def test_keep_and_unread_stay_beyond_the_limit(self) -> None:
        oldest, second = self.ids[0], self.ids[1]
        self.source.set_unread(second, True)
        chats, total = self.service.list_chats_page("user-one", "agent-one", keep=oldest, limit=2)
        self.assertEqual({c["id"] for c in chats}, {*self.ids[-2:], oldest, second})
        self.assertEqual(total, 8)
        self.assertTrue(next(c for c in chats if c["id"] == second)["unread"])

    def test_without_a_limit_everything_is_listed(self) -> None:
        self.assertEqual(len(self.service.list_chats("user-one", "agent-one")), 8)

    def test_hidden_and_task_chats_are_not_counted(self) -> None:
        self.source.set_hidden(self.ids[0], True)
        _, total = self.service.list_chats_page("user-one", "agent-one", limit=2)
        self.assertEqual(total, 7)
        _, total = self.service.list_chats_page("user-one", "agent-one", include_hidden=True, limit=2)
        self.assertEqual(total, 8)

    def test_a_chat_vanishing_between_scan_and_summary_is_skipped(self) -> None:
        real = conv.ConversationsSource.summary

        def vanish(source, chat_id, days=30):
            if chat_id == self.ids[-1]:
                raise FileNotFoundError(chat_id)
            return real(source, chat_id, days)

        with patch.object(conv.ConversationsSource, "summary", autospec=True, side_effect=vanish):
            chats, _ = self.service.list_chats_page("user-one", "agent-one", limit=3)
        self.assertNotIn(self.ids[-1], [c["id"] for c in chats])
        self.assertEqual(len(chats), 2)

    def test_expiry_and_recovery_run_once_per_interval(self) -> None:
        now = [1000.0]
        with patch("src.service.chat.monotonic", side_effect=lambda: now[0]), \
                patch.object(self.service, "_remove_expired") as expired:
            self.service.list_chats("user-one", "agent-one")
            self.service.list_chats("user-one", "agent-one")
            self.assertEqual(expired.call_count, 1)
            now[0] += 31
            self.service.list_chats("user-one", "agent-one")
            self.assertEqual(expired.call_count, 2)

    def test_prune_opens_only_tiny_files(self) -> None:
        for chat in self.ids:
            self.source.append(chat, "assistant", "x" * 5000)  # past the size only a blank file can have
        empty = self.source.create()
        with patch.object(conv, "_is_blank", wraps=conv._is_blank) as blank:
            self.service.list_chats("user-one", "agent-one")
        opened = {call.args[0].stem for call in blank.call_args_list}
        self.assertEqual(opened & set(self.ids), set())
        self.assertNotIn(empty, self.source.chats())

    def test_listing_reads_markers_in_one_pass(self) -> None:
        chat = self.ids[0]
        self.source.set_hidden(chat, True)
        self.source.set_unread(chat, True)
        scan = self.source.listing()
        self.assertEqual(set(scan.files), set(self.ids))
        self.assertEqual((scan.hidden, scan.unread, scan.task), ({chat}, {chat}, set()))
        self.assertNotIn(chat, scan.visible())
        self.assertIn(chat, scan.visible(include_hidden=True))
