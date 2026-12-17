from __future__ import annotations

import unittest

from pydantic import ValidationError

from src.service.chat import ChatAttachment, ChatService
from src.utils.i18n import message

URL = "data:audio/webm;base64," + ("a" * 32)


def audio(**extra) -> dict:
    return {"modality": "audio", "name": "voice-5s.webm", "mime_type": "audio/webm", "format": "webm", "data_url": URL, **extra}


class AttachmentDurationTests(unittest.TestCase):
    def test_a_recording_can_carry_the_length_measured_while_recording(self) -> None:
        self.assertEqual(ChatAttachment.model_validate(audio(duration_seconds=5.2)).model_dump()["duration_seconds"], 5.2)

    def test_the_length_defaults_to_unknown(self) -> None:
        self.assertEqual(ChatAttachment.model_validate(audio()).duration_seconds, 0)

    def test_other_kinds_and_bad_values_are_refused(self) -> None:
        image = {"modality": "image", "name": "a.png", "mime_type": "image/png", "format": "png", "data_url": URL, "duration_seconds": 3}
        with self.assertRaises(ValidationError):
            ChatAttachment.model_validate(image)
        with self.assertRaises(ValidationError):
            ChatAttachment.model_validate(audio(duration_seconds=-1))

    def test_the_queue_preview_keeps_the_length_of_a_recording_only_when_known(self) -> None:
        known = ChatService._queue_preview({"attachments": [audio(duration_seconds=5.2)]})["attachments"][0]
        unknown = ChatService._queue_preview({"attachments": [audio()]})["attachments"][0]
        self.assertEqual(known["duration_seconds"], 5.2)
        self.assertNotIn("duration_seconds", unknown)

    def test_the_player_texts_are_translated(self) -> None:
        for text in ("Voice note", "Play", "Seek", "Playback speed", "Remove {name}"):
            self.assertNotEqual(message("es", text, name="x"), message("en", text, name="x"), text)
        self.assertEqual(message("es", "Open {name}", name="a.png"), "Abrir a.png")


if __name__ == "__main__":
    unittest.main()
