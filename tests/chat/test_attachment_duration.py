from __future__ import annotations

import unittest

from pydantic import ValidationError

from src.service.chat import ChatAttachment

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


if __name__ == "__main__":
    unittest.main()
