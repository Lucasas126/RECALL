import json
import os
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import src.service.chat as chat
from src.admin import chat_naming
from src.config.models import ChatNamingConfig, UserConfig
from src.core.sources.conversations import ChatTask
from src.core.sources.registry import SourceRegistry
from src.service.chat import ChatService


def _call(title) -> dict:
    return {"response": "", "tool_calls": [{"id": "1", "name": "set_chat_title", "arguments": json.dumps({"title": title})}]}


class NameStaleChatsTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = SourceRegistry.for_agent("user-a", "atlas", data_dir=Path(directory.name)).conversations()
        self.service = ChatService(agent_factory=Mock(), dream=Mock())
        self.user = UserConfig(max_level="admin", id="user-a", name="User A", provider={"name": "openrouter"}, agents=["atlas"])
        self.provider = Mock()
        self.provider.invoke_sync.side_effect = lambda *a, **k: _call("Short chat")
        self.active: set[str] = set()
        patches = [
            patch.object(self.service, "_conversations", return_value=self.source),
            patch.object(self.service, "_all_agents", return_value=[("user-a", "atlas")]),
            patch.object(self.service, "_user", return_value=self.user),
            patch.object(self.service, "chat_active", side_effect=lambda _u, _a, c: c in self.active),
            patch.object(chat, "CHAT_NAMING", ChatNamingConfig(model="vendor/small", min_messages=5)),
            patch.object(chat, "get_secret", return_value="key"),
            patch.object(chat, "OpenRouterProvider", return_value=self.provider),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def chat(self, idle_hours: float = 2, *, turns: tuple[str, ...] = ("user", "assistant"), **create) -> str:
        chat_id = self.source.create(**create)
        for role in turns:
            self.source.append(chat_id, role, "hello" if role == "user" else "hi there")
        stamp = (datetime.now() - timedelta(hours=idle_hours)).timestamp()
        os.utime(self.source.resolve(f"{chat_id}.jsonl"), (stamp, stamp))
        self.backdate(chat_id, idle_hours)
        return chat_id

    def backdate(self, chat_id: str, hours: float) -> None:
        """The last turn's own timestamp (what `summary()['updated']` reports) is old too."""
        path = self.source.resolve(f"{chat_id}.jsonl")
        old = (datetime.now().astimezone() - timedelta(hours=hours)).isoformat()
        lines = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        for line in lines:
            line["ts"] = old
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
        stamp = (datetime.now() - timedelta(hours=hours)).timestamp()
        os.utime(path, (stamp, stamp))

    def test_an_idle_short_chat_is_named_with_the_forced_pass(self) -> None:
        chat_id = self.chat()
        totals = self.service.name_stale_chats()
        self.assertEqual(totals, {"eligible": 1, "named": 1, "failed": 0})
        self.assertEqual(self.source.generated_title(chat_id), "Short chat")

    def test_a_chat_idle_for_less_than_an_hour_waits(self) -> None:
        chat_id = self.chat(0.5)
        self.assertEqual(self.service.name_stale_chats()["eligible"], 0)
        self.assertIsNone(self.source.generated_title(chat_id))
        self.provider.invoke_sync.assert_not_called()

    def test_titled_and_renamed_chats_are_untouched(self) -> None:
        generated, renamed = self.chat(), self.chat()
        self.source.set_generated_title(generated, "Existing")
        self.source.rename(renamed, "My own name")
        self.assertEqual(self.service.name_stale_chats()["eligible"], 0)
        self.assertEqual(self.source.generated_title(generated), "Existing")
        self.assertEqual(self.source.generated_title(renamed), "My own name")
        self.provider.invoke_sync.assert_not_called()

    def test_a_title_that_appears_meanwhile_is_never_overwritten(self) -> None:
        chat_id = self.chat()

        def rename_meanwhile(*_a, **_k):
            self.source.rename(chat_id, "Renamed meanwhile")
            return _call("Short chat")

        self.provider.invoke_sync.side_effect = rename_meanwhile
        self.service.name_stale_chats()
        self.assertEqual(self.source.generated_title(chat_id), "Renamed meanwhile")

    def test_internal_and_hidden_chats_are_never_named(self) -> None:
        mark = ChatTask(task_id="t1", parent_agent_id="atlas", parent_chat_id="p", title="x")
        self.chat(task=mark)
        self.chat(task=mark.model_copy(update={"task_id": "t2"}))
        self.chat(disposable=True)
        self.chat(hidden=True)
        self.chat(origin="automation", hidden=True)
        self.chat(origin="automation")
        self.assertEqual(self.service.name_stale_chats()["eligible"], 0)
        self.provider.invoke_sync.assert_not_called()

    def test_a_chat_with_a_reply_in_flight_waits(self) -> None:
        chat_id = self.chat()
        self.active.add(chat_id)
        self.assertEqual(self.service.name_stale_chats()["eligible"], 0)

    def test_a_chat_needs_both_a_user_and_an_assistant_message(self) -> None:
        self.chat(turns=("user",))
        self.assertEqual(self.service.name_stale_chats()["eligible"], 0)

    def test_the_normal_flow_still_waits_for_the_minimum(self) -> None:
        chat_id = self.chat()
        self.service._name_chat("user-a", "atlas", chat_id)
        self.assertIsNone(self.source.generated_title(chat_id))
        self.provider.invoke_sync.assert_not_called()

    def test_one_failing_chat_does_not_stop_the_others(self) -> None:
        first, second = self.chat(), self.chat()
        replies = iter([RuntimeError("provider down"), _call("Second ok")])

        def reply(*_a, **_k):
            item = next(replies)
            if isinstance(item, Exception):
                raise item
            return item

        self.provider.invoke_sync.side_effect = reply
        with self.assertLogs("recall.service", "WARNING"):
            totals = self.service.name_stale_chats()
        self.assertEqual(totals, {"eligible": 2, "named": 1, "failed": 1})
        titled = [c for c in (first, second) if self.source.generated_title(c)]
        self.assertEqual(len(titled), 1)

    def test_user_and_agent_filters(self) -> None:
        self.chat()
        self.assertEqual(self.service.name_stale_chats(user_id="user-b")["eligible"], 0)
        self.assertEqual(self.service.name_stale_chats(agent_id="other")["eligible"], 0)
        self.assertEqual(self.service.name_stale_chats(user_id="user-a", agent_id="atlas")["eligible"], 1)

    def test_dry_run_calls_no_model_and_stores_nothing(self) -> None:
        chat_id = self.chat()
        self.assertEqual(self.service.name_stale_chats(dry_run=True), {"eligible": 1, "named": 0, "failed": 0})
        self.assertIsNone(self.source.generated_title(chat_id))
        self.provider.invoke_sync.assert_not_called()

    def test_the_admin_command_prints_the_counts(self) -> None:
        self.chat()
        args = SimpleNamespace(user="", agent="", dry_run=True)
        with patch("builtins.print") as printed:
            self.assertEqual(chat_naming.run(args, self.service), 0)
        self.assertIn("1 chat(s) would be named", printed.call_args.args[0])
        args.dry_run = False
        with patch("builtins.print") as printed:
            chat_naming.run(args, self.service)
        self.assertIn("1 named", printed.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
