from __future__ import annotations

from threading import Timer

from fastapi.testclient import TestClient

from src.web.app import create_app
from tests.support.auth_helpers import login
from tests.tasks.test_service_steering import SteeringFixture


class MessageQueueApiTests(SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        app = create_app(self.service)
        self.client = TestClient(app)
        self.anonymous = TestClient(app)
        self.other = TestClient(app)
        login(self.client, "user-one")
        login(self.other, "user-two")
        self.path = f"/api/agents/agent-one/chats/{self.chat}/queue"

    def test_routes_validate_payload_and_ownership(self) -> None:
        for method, suffix, kwargs in (
            ("POST", "", {"json": {"content": "Hi"}}), ("GET", "", {}), ("DELETE", "/item", {}), ("POST", "/send", {}),
        ):
            self.assertEqual(self.anonymous.request(method, self.path + suffix, **kwargs).status_code, 401)
            self.assertEqual(self.other.request(method, self.path + suffix, **kwargs).status_code, 404)
        self.assertEqual(self.client.post(self.path, json={}).status_code, 400)
        self.assertEqual(self.client.post(self.path, json={"attachments": [{}]}).status_code, 422)
        self.assertEqual(self.client.post(self.path + "/send").status_code, 400)
        result = self.client.delete(self.path + "/missing")
        self.assertEqual(result.status_code, 404)
        self.assertEqual(result.json()["code"], "unknown_queue_item")
        result = self.client.post(self.path, json={"content": "Idle"})
        self.assertEqual((result.status_code, result.json()), (202, {"status": "sent"}))

    def test_queue_crud_and_steering_sse(self) -> None:
        started, release = self._gate("Original")
        original = self._send("Original")
        self.assertTrue(started.wait(2))
        result = self.client.post(self.path, json={"content": "Remove"})
        self.assertEqual(result.status_code, 202)
        self.assertEqual(result.json()["status"], "queued")
        item = result.json()["item"]
        self.assertEqual(self.client.get(self.path).json(), {"items": [item]})
        result = self.client.delete(f"{self.path}/{item['id']}")
        self.assertEqual((result.status_code, result.json()), (200, {"items": []}))
        self.assertEqual(self.client.post(self.path, json={"content": "Keep"}).status_code, 202)
        # Release only once the route has cancelled the active reply.
        token = self.calls[("user-one", "agent-one")][0]["cancellation"]
        def release_when_steered():
            if token.is_cancelled():
                release.set()
            elif not release.is_set():
                timer = Timer(.01, release_when_steered)
                timer.daemon = True
                timer.start()
        release_when_steered()
        try:
            result = self.client.post(self.path + "/send")
        finally:
            release.set()
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.headers["content-type"].startswith("text/event-stream"))
        self.assertEqual(result.headers["X-Accel-Buffering"], "no")
        self.assertIn('data: "Answer: Keep"', result.text)
        self.assertIn("event: done", result.text)
        self.assertEqual(list(original)[-1].data["reason"], "replaced")
        self.assertEqual(self.client.get(self.path).json(), {"items": []})
