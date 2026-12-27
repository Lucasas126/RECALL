from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import yaml
from fastapi.testclient import TestClient

from src.config.loader import load_agent
from src.core.review import ReviewQueue
from src.core.sources.conversations import ConversationsSource
from src.core.sources.registry import SourceRegistry
from src.service.chat import ChatService
from src.service.dream import DreamDependencies, DreamManager
from src.web.app import create_app
from tests.agent.dream.test_dream import ScriptedProvider
from tests.support.auth_helpers import TEST_PASSWORD_HASH, login


class PendingFingerprintTests(unittest.TestCase):
    """`ReviewQueue.pending_fingerprint` and the list poll's `X-Dreams-Rev` (synthetic users and chats only)."""

    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.config_dir, self.data_dir = root / "config", root / "data"
        for user in ("user-a", "user-b"):
            agents = self.config_dir / user / "agents"
            agents.mkdir(parents=True)
            (self.config_dir / user / "user.yaml").write_text(
                f"id: {user}\nname: {user}\nmax_level: admin\nprovider: {{name: ollama}}\nagents: [nova, plain]\npassword_hash: '{TEST_PASSWORD_HASH}'\n",
                encoding="utf-8",
            )
            (agents / "nova.yaml").write_text(yaml.safe_dump({"id": "nova", "name": "Nova"}), encoding="utf-8")
            (agents / "plain.yaml").write_text(
                yaml.safe_dump({"id": "plain", "name": "Plain", "chat_config": {"has_memory": False}}), encoding="utf-8",
            )
            for agent in ("nova", "plain"):
                soul = self.data_dir / user / agent / "SOUL.md"
                soul.parent.mkdir(parents=True)
                soul.write_text("I am an example.", encoding="utf-8")
        for target in ("src.config.loader.CONFIG_DIR", "src.service.chat.CONFIG_DIR"):
            patcher = patch(target, self.config_dir)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in ("src.config.loader.DATA_DIR", "src.service.chat.DATA_DIR", "src.core.sources.registry.DATA_DIR"):
            patcher = patch(target, self.data_dir)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.dream = DreamManager(DreamDependencies(
            resolve_agent=load_agent, provider=lambda _: ScriptedProvider([]),
            registry=lambda config: SourceRegistry.for_agent(config.user_id, config.id),
        ))
        self.service = ChatService(agent_factory=Mock(side_effect=AssertionError("no model")), dream=self.dream)
        app = create_app(self.service)
        self.client_a, self.client_b = TestClient(app), TestClient(app)
        for client, user in ((self.client_a, "user-a"), (self.client_b, "user-b")):
            client.__enter__()
            self.addCleanup(client.__exit__, None, None, None)
            login(client, user)

    def sources(self, user: str = "user-a", agent: str = "nova"):
        return SourceRegistry.for_agent(user, agent)

    def queue(self, user: str = "user-a") -> ReviewQueue:
        sources = self.sources(user)
        return ReviewQueue(sources.conversations(), sources.dream_state())

    def chat(self, text: str = "hello", user: str = "user-a") -> str:
        chats = self.sources(user).conversations()
        chat_id = chats.create()
        chats.append(chat_id, "user", text)
        return chat_id

    def test_fingerprint_is_stable_and_follows_transcripts_watermarks_and_disposable_marks(self) -> None:
        queue = self.queue()
        empty = queue.pending_fingerprint()
        self.assertEqual(queue.pending_fingerprint(), empty)
        first, second = self.chat(), self.chat()
        grown = queue.pending_fingerprint()
        self.assertNotEqual(grown, empty)
        self.assertEqual(queue.pending_fingerprint(), grown)  # nothing changed: same digest
        state = self.sources().dream_state()
        state.update_state(lambda data: data["chats"].update({first: {"reviewed_until": 1}}))
        reviewed = queue.pending_fingerprint()
        self.assertNotEqual(reviewed, grown)
        self.sources().conversations().append(second, "assistant", "a reply")
        replied = queue.pending_fingerprint()
        self.assertNotEqual(replied, reviewed)
        self.sources().conversations().set_disposable(second, True)
        self.assertNotEqual(queue.pending_fingerprint(), replied)

    def test_a_disposable_chat_is_left_out_of_the_digest(self) -> None:
        queue = self.queue()
        kept = self.chat()
        digest = queue.pending_fingerprint()
        secret = self.chat("private")
        self.sources().conversations().set_disposable(secret, True)
        with_disposable = queue.pending_fingerprint()
        self.assertEqual(with_disposable, digest)  # created disposable-marked: never part of it
        self.sources().conversations().append(secret, "assistant", "more private text")
        self.assertEqual(queue.pending_fingerprint(), digest)  # nor does its activity move the digest
        self.sources().conversations().append(kept, "assistant", "reply")
        self.assertNotEqual(queue.pending_fingerprint(), digest)

    def test_fingerprint_and_digest_parse_no_transcript(self) -> None:
        for _ in range(3):
            self.chat()
        with patch.object(ConversationsSource, "turn_count", side_effect=AssertionError("parsed a transcript")), \
                patch.object(ConversationsSource, "load", side_effect=AssertionError("parsed a transcript")), \
                patch.object(ConversationsSource, "summary", side_effect=AssertionError("parsed a transcript")):
            self.queue().pending_fingerprint()
            overview = self.dream.overview("user-a", "nova", count_pending=False)
            self.assertNotIn("pending", overview)
            self.assertRegex(overview["pending_rev"], r"^[0-9a-f]{12}$")
        # the list itself shows chat summaries, but the dream digest of the poll never counts turns
        with patch.object(ConversationsSource, "turn_count", side_effect=AssertionError("counted turns")):
            self.assertEqual(self.client_a.get("/api/chats").status_code, 200)

    def test_overview_contract_for_the_poll_and_for_the_full_list(self) -> None:
        self.chat()
        self.chat()
        poll = self.dream.overview("user-a", "nova", count_pending=False)
        full = self.dream.overview("user-a", "nova")
        self.assertEqual(full["pending"], 2)
        self.assertNotIn("pending_rev", full)
        self.assertNotIn("pending", poll)
        self.assertEqual(poll["pending_rev"], self.queue().pending_fingerprint())
        self.assertEqual({k: v for k, v in poll.items() if k != "pending_rev"}, {k: v for k, v in full.items() if k != "pending"})

    def test_x_dreams_rev_changes_exactly_when_the_pending_count_does(self) -> None:
        digest = lambda: self.client_a.get("/api/chats").headers["X-Dreams-Rev"]
        pending = lambda: {d["agent_id"]: d["pending"] for d in self.client_a.get("/api/dreams").json()}
        start = digest()
        self.assertEqual(digest(), start)
        self.assertEqual(pending(), {"nova": 0})
        first = self.chat()
        after_chat = digest()
        self.assertNotEqual(after_chat, start)
        self.assertEqual(pending(), {"nova": 1})
        self.assertEqual(digest(), after_chat)
        self.sources().dream_state().update_state(lambda data: data["chats"].update({first: {"reviewed_until": 1}}))
        after_review = digest()
        self.assertNotEqual(after_review, after_chat)
        self.assertEqual(pending(), {"nova": 0})
        self.sources().conversations().append(first, "assistant", "new turn")
        self.assertNotEqual(digest(), after_review)
        self.assertEqual(pending(), {"nova": 1})
        # the count of /api/dreams matches the review queue and the dream status, for every state above
        self.assertEqual(self.client_a.get("/api/agents/nova/dream/status").json()["pending_chats"], 1)
        self.assertEqual(self.queue().pending_count(), len(self.queue().pending()))

    def test_agent_without_memory_is_not_listed_and_does_not_move_the_digest(self) -> None:
        self.assertEqual([d["agent_id"] for d in self.client_a.get("/api/dreams").json()], ["nova"])
        self.assertIsNone(self.dream.overview("user-a", "plain", count_pending=False))
        self.assertIsNone(self.dream.overview("user-a", "plain"))
        start = self.client_a.get("/api/chats").headers["X-Dreams-Rev"]
        plain = self.sources("user-a", "plain").conversations()
        chat_id = plain.create()
        plain.append(chat_id, "user", "hello")
        self.assertEqual(self.client_a.get("/api/chats").headers["X-Dreams-Rev"], start)
        self.assertEqual([d["agent_id"] for d in self.service.running_dreams("user-a", count_pending=False)], ["nova"])

    def test_digest_and_counts_do_not_cross_users(self) -> None:
        digest = lambda client: client.get("/api/chats").headers["X-Dreams-Rev"]
        a_start, b_start = digest(self.client_a), digest(self.client_b)
        self.assertEqual(a_start, b_start)  # same empty overview shape, same digest: nothing of either leaks
        self.chat("only for user-b", user="user-b")
        self.assertEqual(digest(self.client_a), a_start)
        self.assertNotEqual(digest(self.client_b), b_start)
        self.assertEqual(self.client_a.get("/api/dreams").json()[0]["pending"], 0)
        self.assertEqual(self.client_b.get("/api/dreams").json()[0]["pending"], 1)
        self.assertEqual(ChatService.running_dreams(self.service, "user-a")[0]["pending"], 0)


if __name__ == "__main__":
    unittest.main()
