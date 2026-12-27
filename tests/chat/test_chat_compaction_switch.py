"""The per-chat automatic compaction switch and the trigger preference over HTTP."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.web.app import create_app
from tests.chat.test_chat_models import ModelFixture
from tests.support.auth_helpers import login


class HttpTests(ModelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.client = TestClient(create_app(self.service))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        login(self.client, "user-one")
        self.base = f"/api/agents/agent-one/chats/{self.chat}"

    def test_set_and_read_the_switch(self) -> None:
        self.assertTrue(self.client.get(self.base + "/models").json()["compaction"]["auto"])
        self.assertFalse(self.client.put(self.base + "/compaction", json={"auto": False}).json()["auto"])
        self.assertFalse(self.client.get(self.base + "/models").json()["compaction"]["auto"])
        self.assertTrue(self.client.put(self.base + "/compaction", json={"auto": True}).json()["auto"])

    def test_invalid_bodies_and_unknown_chats(self) -> None:
        for body in ({}, {"auto": "no"}, {"auto": None}, {"auto": 0}):
            self.assertEqual(self.client.put(self.base + "/compaction", json=body).status_code, 422)
        self.assertEqual(self.client.put("/api/agents/agent-one/chats/missing/compaction", json={"auto": False}).status_code, 404)

    def test_another_user_cannot_switch_the_chat(self) -> None:
        other = TestClient(create_app(self.service))
        with other:
            login(other, "user-two")
            self.assertIn(other.put(self.base + "/compaction", json={"auto": False}).status_code, (403, 404))
        self.assertTrue(self.service.get_chat_models("user-one", "agent-one", self.chat)["compaction"]["auto"])

    def test_the_trigger_preference_is_validated_reported_and_applied(self) -> None:
        info = self.client.get("/api/preferences").json()["defaults"]["compaction_trigger_percent"]
        self.assertEqual(info, {"default": 50, "min": 21, "max": 90})
        saved = self.client.patch("/api/preferences", json={"compaction_trigger_percent": 70}).json()
        self.assertEqual(saved["compaction_trigger_percent"], 70)
        body = self.client.get(self.base + "/models").json()["compaction"]
        self.assertEqual((body["trigger"], body["trigger_source"]), (70, "preference"))
        for bad in (20, 91, 0, "60", 55.5):
            self.assertEqual(self.client.patch("/api/preferences", json={"compaction_trigger_percent": bad}).status_code, 422)
        self.client.patch("/api/preferences", json={"compaction_trigger_percent": None})
        self.assertEqual(self.client.get(self.base + "/models").json()["compaction"]["trigger"], 50)
