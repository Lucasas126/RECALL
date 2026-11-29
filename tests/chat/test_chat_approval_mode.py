"""A chat's approval mode: storage, the user's default, the HTTP endpoints and the run context."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from src.core.sources.conversations import ChatMetadataError, ConversationsSource
from src.web.app import create_app
from tests.chat.test_chat_models import ModelFixture
from tests.support.auth_helpers import login


class StorageTests(unittest.TestCase):
    def test_sidecar_roundtrip_clear_delete_and_invalid(self) -> None:
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = ConversationsSource(root)
            chat = source.create()
            self.assertIsNone(source.approval_mode_selection(chat))
            source.set_approval_mode(chat, "smart")
            self.assertEqual(ConversationsSource(root).approval_mode_selection(chat), "smart")
            source.set_approval_mode(chat, None)
            self.assertIsNone(source.approval_mode_selection(chat))
            source.set_approval_mode(chat, "manual")
            source.delete_chat(chat)
            self.assertEqual(list(root.iterdir()), [])
            chat = source.create()
            (root / f"{chat}.approval.json").write_text('{"mode": "yolo"}', encoding="utf-8")
            with self.assertRaises(ChatMetadataError):
                source.approval_mode_selection(chat)
            with self.assertRaises(FileNotFoundError):
                source.set_approval_mode("missing", "smart")


class ServiceTests(ModelFixture):
    def test_a_new_chat_follows_the_user_default_and_the_chat_choice_wins(self) -> None:
        mode = lambda: self.service.get_chat_models("user-one", "agent-one", self.chat)["approval_mode"]
        self.assertEqual(mode(), {"override": None, "default": "normal", "effective": "normal"})
        self.service.set_chat_approval_mode("user-one", "agent-one", self.chat, "smart")
        self.assertEqual(mode(), {"override": "smart", "default": "normal", "effective": "smart"})
        self.assertEqual(self.service.approval_mode("user-one", "agent-one", self.chat), "smart")
        other = self.sources[("user-one", "agent-one")].create()
        self.assertEqual(self.service.approval_mode("user-one", "agent-one", other), "normal")
        self.service.set_chat_approval_mode("user-one", "agent-one", self.chat, None)
        self.assertEqual(mode()["override"], None)

    def test_the_user_default_comes_from_the_preference_then_user_yaml(self) -> None:
        from src.config.preferences import UserPreferences

        self.assertEqual(self.service.get_preferences("user-one")["defaults"]["approval_mode"], "normal")
        saved = self.service.update_preferences("user-one", UserPreferences(approval_mode="manual"))
        self.assertEqual(saved["approval_mode"], "manual")
        self.assertEqual(self.service.approval_mode("user-one", "agent-one", self.chat), "manual")
        self.service.update_preferences("user-one", UserPreferences(approval_mode=None))
        self.assertEqual(self.service.approval_mode("user-one", "agent-one", self.chat), "normal")

    def test_a_task_chat_follows_its_launcher_and_cannot_be_set(self) -> None:
        from src.core.sources.conversations import ChatTask
        from src.utils.i18n import InputError

        source = self.sources[("user-one", "agent-one")]
        self.service.set_chat_approval_mode("user-one", "agent-one", self.chat, "unrestricted")
        mark = ChatTask(task_id="t1", parent_agent_id="agent-one", parent_chat_id=self.chat)
        child = source.create(task=mark, origin="task")
        self.assertEqual(self.service.approval_mode("user-one", "agent-one", child), "unrestricted")
        with self.assertRaises(InputError):
            self.service.set_chat_approval_mode("user-one", "agent-one", child, "normal")
        unattended = source.create(task=ChatTask(task_id="t2", parent_agent_id="agent-one", parent_chat_id=self.chat, unattended=True), origin="task")
        self.assertEqual(self.service.approval_mode("user-one", "agent-one", unattended), "normal")


    def test_a_worker_run_carries_the_launchers_mode_and_the_reviewer(self) -> None:
        from unittest.mock import patch

        from src.core.sources.conversations import ChatTask
        from src.terminal.context import current_run

        source = self.sources[("user-one", "agent-one")]
        self.service.set_chat_approval_mode("user-one", "agent-one", self.chat, "smart")
        child = source.create(task=ChatTask(task_id="abc123abc123", parent_agent_id="agent-one", parent_chat_id=self.chat), origin="task")
        seen: list = []

        def capture(*args, **kwargs):
            run = current_run()
            seen.append((run.mode(), run.review is not None, run.approval_target))
            self.service.set_chat_approval_mode("user-one", "agent-one", self.chat, "manual")  # changed mid-run
            seen.append(run.mode())
            return iter(())

        with patch.object(type(self.service), "_run", side_effect=capture):
            list(self.service.send("user-one", "agent-one", child, "work", internal_task=True))
        self.assertEqual(seen[0], ("smart", True, ("agent-one", self.chat)))
        self.assertEqual(seen[1], "manual")


class HttpTests(ModelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.client = TestClient(create_app(self.service))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        login(self.client, "user-one")
        self.url = f"/api/agents/agent-one/chats/{self.chat}/approval-mode"

    def test_set_read_and_clear_over_http(self) -> None:
        response = self.client.put(self.url, json={"mode": "unrestricted"})
        self.assertEqual(response.json(), {"override": "unrestricted", "default": "normal", "effective": "unrestricted"})
        self.assertEqual(self.client.get(self.url.removesuffix("/approval-mode") + "/models").json()["approval_mode"]["effective"], "unrestricted")
        self.assertEqual(self.client.put(self.url, json={"mode": "yolo"}).status_code, 422)
        self.assertEqual(self.client.put(self.url, json={}).status_code, 422)
        self.assertEqual(self.client.put(self.url, json={"mode": None}).json()["override"], None)
        missing = "/api/agents/agent-one/chats/missing/approval-mode"
        self.assertEqual(self.client.put(missing, json={"mode": "smart"}).status_code, 404)

    def test_the_default_is_a_preference(self) -> None:
        body = self.client.patch("/api/preferences", json={"approval_mode": "smart"}).json()
        self.assertEqual(body["approval_mode"], "smart")
        self.assertEqual(self.client.put(self.url, json={"mode": None}).json()["effective"], "smart")
        self.assertEqual(self.client.patch("/api/preferences", json={"approval_mode": "yolo"}).status_code, 422)


class ReviewerPromptPreferenceTests(ModelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.client = TestClient(create_app(self.service))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        login(self.client, "user-one")

    def test_patch_saves_trims_resets_and_reports_the_default(self) -> None:
        body = self.client.get("/api/preferences").json()
        info = body["defaults"]["approval_review_prompt"]
        self.assertEqual((info["default"], info["max"]), ("", 4000))
        self.assertIn("Escalate", info["builtin"])
        saved = self.client.patch("/api/preferences", json={"approval_review_prompt": "  Approve builds.  "}).json()
        self.assertEqual(saved["approval_review_prompt"], "Approve builds.")
        self.assertEqual(self.service.reviewer_guidance("user-one"), "Approve builds.")
        for reset in (None, "   "):
            self.client.patch("/api/preferences", json={"approval_review_prompt": "x"})
            self.client.patch("/api/preferences", json={"approval_review_prompt": reset})
            self.assertIsNone(self.client.get("/api/preferences").json()["approval_review_prompt"])
            self.assertEqual(self.service.reviewer_guidance("user-one"), "")

    def test_over_the_limit_or_not_text_is_refused(self) -> None:
        self.assertEqual(self.client.patch("/api/preferences", json={"approval_review_prompt": "x" * 4001}).status_code, 422)
        self.assertEqual(self.client.patch("/api/preferences", json={"approval_review_prompt": 5}).status_code, 422)

    def test_the_review_reads_the_saved_text_at_each_review(self) -> None:
        from unittest.mock import patch

        seen = []
        with patch("src.service.chat.reviewer.review", side_effect=lambda *a, **k: seen.append(k["guidance"])):
            self.service.review_approval("user-one", {"agent_id": "agent-one", "chat_id": self.chat})
            self.client.patch("/api/preferences", json={"approval_review_prompt": "Be strict."})
            self.service.review_approval("user-one", {"agent_id": "agent-one", "chat_id": self.chat})
        self.assertEqual(seen, ["", "Be strict."])


if __name__ == "__main__":
    unittest.main()
