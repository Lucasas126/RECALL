"""Reading a chat without the bytes of its attachments, one turn or the last answers, without parsing the rest."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.core.sources.conversations import ConversationsSource

AUDIO = "data:audio/webm;base64," + "A" * 200_000


class LightLoadTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = ConversationsSource(Path(directory.name))
        self.chat = self.source.create()
        # a turn as older versions stored it: the recording inline (new turns keep a reference to the chat's media folder)
        with open(self.source._path(self.chat), "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"role": "user", "content": "hello", "ts": "2026-01-01T10:00:00+00:00", "media": [
                {"name": "voice.webm", "modality": "audio", "mime_type": "audio/webm", "data_url": AUDIO}]}) + "\n")
        self.source.append(self.chat, "assistant", "first answer")
        self.source.append(self.chat, "user", "again")
        self.source.append(self.chat, "assistant", "second answer")

    def test_light_load_keeps_every_turn_and_drops_only_the_attachment_bytes(self) -> None:
        full, light = self.source.load(self.chat), self.source.load(self.chat, light=True)
        self.assertEqual(len(full), len(light))
        self.assertEqual(full[0]["media"][0]["data_url"], AUDIO)
        self.assertEqual(light[0]["media"], [{"name": "voice.webm", "modality": "audio", "mime_type": "audio/webm"}])
        for a, b in zip(full, light):
            self.assertEqual({k: v for k, v in a.items() if k != "media"}, {k: v for k, v in b.items() if k != "media"})

    def test_a_line_that_only_mentions_media_in_text_is_read_unchanged(self) -> None:
        self.source.append(self.chat, "user", 'the word "media" in a message')
        self.assertEqual(self.source.load(self.chat, light=True)[-1]["content"], 'the word "media" in a message')

    def test_load_reads_a_line_separator_inside_a_message_as_text(self) -> None:
        self.source.append(self.chat, "assistant", "a\u2028b")
        self.assertEqual(self.source.load(self.chat)[-1]["content"], "a\u2028b")

    def test_turn_reads_one_whole_turn_through_the_index(self) -> None:
        with patch.object(ConversationsSource, "load", side_effect=AssertionError("the whole chat was parsed")):
            first = self.source.turn(self.chat, 0)
            self.assertEqual(first["media"][0]["data_url"], AUDIO)
            self.assertEqual(self.source.turn(self.chat, 3)["content"], "second answer")
            self.assertIsNone(self.source.turn(self.chat, 99))
            self.assertIsNone(self.source.turn(self.chat, -1))

    def test_last_assistant_reads_only_assistant_turns_from_a_position(self) -> None:
        with patch.object(ConversationsSource, "load", side_effect=AssertionError("the whole chat was parsed")):
            self.assertEqual([t["content"] for t in self.source.last_assistant(self.chat)], ["first answer", "second answer"])
            self.assertEqual([t["content"] for t in self.source.last_assistant(self.chat, 2)], ["second answer"])
            self.assertEqual(self.source.last_assistant(self.chat, 4), [])

    def test_a_damaged_line_still_raises_in_a_light_load(self) -> None:
        with open(self.source._path(self.chat), "a", encoding="utf-8") as handle:
            handle.write('{"role": "user", "media": [broken\n')
        with self.assertRaises(json.JSONDecodeError):
            self.source.load(self.chat, light=True)


if __name__ == "__main__":
    unittest.main()
