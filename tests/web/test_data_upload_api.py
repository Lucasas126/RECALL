from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from src.config.models import UploadsConfig
from src.web.app import create_app
from tests.support.auth_helpers import login
from tests.tasks.test_service_steering import SteeringFixture

OCTET = {"Content-Type": "application/octet-stream"}


class DataUploadApiTests(SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        app = create_app(self.service)
        self.client = TestClient(app)
        self.anonymous = TestClient(app)
        self.other = TestClient(app)
        login(self.client, "user-one")
        login(self.other, "user-two")
        self.url = f"/api/agents/agent-one/chats/{self.chat}/uploads"
        limit = patch("src.service.chat.UPLOADS", UploadsConfig(max_data_file_mib=1))
        limit.start()
        self.addCleanup(limit.stop)

    def _upload(self, name: str, data: bytes, client=None):
        return (client or self.client).post(self.url, params={"name": name}, content=data, headers=OCTET)

    def _stored(self, user: str = "user-one") -> list:
        folder = self.root / "uploads-data" / user / ".uploads" / self.chat
        return sorted(folder.iterdir()) if folder.exists() else []

    def test_upload_stores_the_file_and_returns_a_reference(self) -> None:
        reply = self._upload("../../data.csv", b"a,b\n1,2\n")
        self.assertEqual(reply.status_code, 201)
        body = reply.json()
        self.assertEqual(body["size"], 8)
        stored = self._stored()
        self.assertEqual([f"{self.chat}/{p.name}" for p in stored], [body["upload"]])
        self.assertTrue(stored[0].name.endswith("-data.csv"))
        self.assertEqual(stored[0].read_bytes(), b"a,b\n1,2\n")

    def test_size_cap_is_enforced_and_nothing_is_kept(self) -> None:
        reply = self._upload("big.csv", b"x" * (1024 * 1024 + 1))
        self.assertEqual(reply.status_code, 413)
        self.assertEqual(reply.json()["code"], "upload_too_large")
        self.assertEqual(self._stored(), [])
        chunks = (b"y" * 400_000 for _ in range(4))  # no Content-Length: the cap trips while streaming
        reply = self.client.post(self.url, params={"name": "s.csv"}, content=chunks, headers=OCTET)
        self.assertEqual(reply.status_code, 413)
        self.assertEqual(self._stored(), [])

    def test_refusals(self) -> None:
        self.assertEqual(self._upload("a.csv", b"x", self.anonymous).status_code, 401)
        self.assertEqual(self._upload("a.csv", b"x", self.other).status_code, 404)
        self.assertEqual(self._upload("a.exe", b"x").status_code, 400)
        wrong = self.client.post(self.url, params={"name": "a.csv"}, content=b"x", headers={"Content-Type": "text/plain"})
        self.assertEqual(wrong.status_code, 400)
        missing = self.client.post(self.url.replace(self.chat, "nochat"), params={"name": "a.csv"}, content=b"x", headers=OCTET)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(self._stored(), [])

    def test_message_references_the_file_and_the_model_never_gets_it(self) -> None:
        body = self._upload("rows.csv", b'id,note\n1,"a\nb"\n2,c\n').json()
        attachment = {"modality": "data", "name": "rows.csv", "mime_type": "text/csv", "format": "csv", "upload": body["upload"]}
        reply = self.client.post(
            f"/api/agents/agent-one/chats/{self.chat}/messages", json={"content": "look", "attachments": [attachment]},
        )
        self.assertEqual(reply.status_code, 200)
        user_turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        text = user_turn["content"]
        self.assertIn("[FILE] Original of 'rows.csv'", text)
        self.assertIn(f"uploads:{body['upload']}", text)
        self.assertIn("2 rows", text)
        self.assertIn("header: id, note", text)
        sent = self._context()[-1]["content"]
        self.assertIsInstance(sent, str)  # plain text: no file part
        self.assertNotIn("a\nb", sent)

    def test_message_cannot_reference_foreign_or_invalid_files(self) -> None:
        self._upload("rows.csv", b"a\n")
        mine = self._stored()[0].name
        for reference in (f"{self.chat}/../../../user-two/x.csv", f"../{self.chat}/{mine}", "other/" + mine, f"{self.chat}/gone.csv"):
            attachment = {"modality": "data", "name": "rows.csv", "mime_type": "text/csv", "format": "csv", "upload": reference}
            reply = self.client.post(
                f"/api/agents/agent-one/chats/{self.chat}/messages", json={"content": "x", "attachments": [attachment]},
            )
            self.assertIn(reply.status_code, (400, 404), reference)
        attachment = {"modality": "data", "name": "rows.csv", "mime_type": "text/csv", "format": "csv", "upload": f"{self.chat}/{mine}"}
        other = self.other.post(
            "/api/agents/agent-one/chats/x/messages", json={"content": "x", "attachments": [attachment]},
        )
        self.assertEqual(other.status_code, 404)
        inline = dict(attachment, upload="", data_url="data:text/csv;base64," + "QQ==" * 10)
        self.assertEqual(self.client.post(
            f"/api/agents/agent-one/chats/{self.chat}/messages", json={"content": "x", "attachments": [inline]},
        ).status_code, 422)

    def test_queue_validates_the_reference(self) -> None:
        attachment = {"modality": "data", "name": "r.csv", "mime_type": "text/csv", "format": "csv", "upload": f"{self.chat}/nope.csv"}
        reply = self.client.post(f"/api/agents/agent-one/chats/{self.chat}/queue", json={"attachments": [attachment]})
        self.assertEqual(reply.status_code, 400)
