from __future__ import annotations

import base64
import threading
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from src.config.preferences import UserPreferences
from src.web.app import create_app
from tests.support.auth_helpers import login
from tests.tasks.test_service_steering import SteeringFixture

OCTET = {"Content-Type": "application/octet-stream"}
AUDIO = b"recorded audio bytes"


class VoiceTranscriptionApiTests(SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        app = create_app(self.service)
        self.client = TestClient(app)
        self.other = TestClient(app)
        self.anonymous = TestClient(app)
        login(self.client, "user-one")
        login(self.other, "user-two")
        self.url = "/api/agents/agent-one/voice/transcriptions"
        self.transcriber = Mock()
        self.transcriber.transcribe.return_value = "Early text"
        resolved = Mock(provider_name="openrouter", api_key="test", require_zdr=False)
        for target in (patch("src.service.chat.load_agent", return_value=resolved),
                       patch("src.service.chat.OpenRouterProvider", return_value=self.transcriber)):
            target.start()
            self.addCleanup(target.stop)

    def _enable(self, user: str = "user-one") -> None:
        self.service._preferences.update(user, UserPreferences(early_voice_transcription=True))

    def _start(self, client=None, data: bytes = AUDIO):
        return (client or self.client).post(self.url, params={"format": "webm"}, content=data, headers=OCTET)

    def _done(self, transcription_id: str) -> dict:
        for _ in range(300):
            body = self.client.get(f"{self.url}/{transcription_id}").json()
            if body["status"] != "pending":
                return body
            threading.Event().wait(0.01)
        self.fail("still pending")

    def _recording(self, **extra) -> dict:
        return {"name": "voice-2s.webm", "modality": "audio", "mime_type": "audio/webm", "format": "webm",
                "data_url": "data:audio/webm;base64," + base64.b64encode(AUDIO).decode(), **extra}

    def _send(self, attachment: dict):
        reply = self.client.post(f"/api/agents/agent-one/chats/{self.chat}/messages",
                                 json={"content": "", "attachments": [attachment]})
        self.assertEqual(reply.status_code, 200, reply.text)
        reply.read()
        self._finish_workers()
        turns = [t for t in self.sources[("user-one", "agent-one")].load(self.chat) if t["role"] == "user"]
        return turns[-1]

    def test_off_by_default_refuses(self) -> None:
        reply = self._start()
        self.assertEqual(reply.status_code, 400)
        self.assertEqual(reply.json()["code"], "voice_early_off")
        self.transcriber.transcribe.assert_not_called()

    def test_start_returns_an_id_then_the_text(self) -> None:
        self._enable()
        reply = self._start()
        self.assertEqual(reply.status_code, 202)
        body = reply.json()
        self.assertEqual(body["status"], "pending")
        self.assertEqual(self._done(body["id"]), {"id": body["id"], "status": "done", "text": "Early text"})

    def test_refusals_and_isolation(self) -> None:
        self._enable()
        self._enable("user-two")
        self.assertEqual(self._start(self.anonymous).status_code, 401)
        self.assertEqual(self._start(data=b"").status_code, 400)
        wrong = self.client.post(self.url, params={"format": "webm"}, content=AUDIO, headers={"Content-Type": "text/plain"})
        self.assertEqual(wrong.status_code, 400)
        transcription_id = self._start().json()["id"]
        self.assertEqual(self.other.get(f"{self.url}/{transcription_id}").status_code, 404)
        self.assertEqual(self.other.delete(f"{self.url}/{transcription_id}").status_code, 204)  # nothing of theirs
        self.assertEqual(self._done(transcription_id)["status"], "done", "still there for its owner")

    def test_delete_discards(self) -> None:
        self._enable()
        transcription_id = self._start().json()["id"]
        self.assertEqual(self.client.delete(f"{self.url}/{transcription_id}").status_code, 204)
        self.assertEqual(self.client.get(f"{self.url}/{transcription_id}").status_code, 404)

    def test_send_reuses_the_early_text_without_transcribing_again(self) -> None:
        self._enable()
        transcription_id = self._start().json()["id"]
        self._done(transcription_id)
        turn = self._send(self._recording(transcript_id=transcription_id))
        self.assertEqual(self.transcriber.transcribe.call_count, 1)
        self.assertEqual(turn["media"][0]["transcript"], "Early text")
        self.assertIn("Early text", str(turn["content"]))
        self.assertIn("[FILE] Original of 'voice-2s.webm'", str(turn["content"]), "the original audio is still saved")

    def test_send_uses_the_text_the_person_corrected(self) -> None:
        self._enable()
        transcription_id = self._start().json()["id"]
        turn = self._send(self._recording(transcript_id=transcription_id, transcript="Corrected text"))
        self.assertEqual(turn["media"][0]["transcript"], "Corrected text")

    def test_send_falls_back_when_the_id_is_unknown_or_failed(self) -> None:
        self.transcriber.transcribe.return_value = "Heard on send"
        turn = self._send(self._recording(transcript_id="missing-id-1234"))
        self.assertEqual(turn["media"][0]["transcript"], "Heard on send")
        self._enable()
        self.transcriber.transcribe.side_effect = [RuntimeError("provider down"), "Second try"]
        transcription_id = self._start().json()["id"]
        self.assertEqual(self._done(transcription_id)["status"], "failed")
        turn = self._send(self._recording(transcript_id=transcription_id))
        self.assertEqual(turn["media"][0]["transcript"], "Second try")

    def test_send_without_an_id_is_unchanged(self) -> None:
        self.transcriber.transcribe.return_value = "As today"
        turn = self._send(self._recording())
        self.assertEqual(turn["media"][0]["transcript"], "As today")
