from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.chat import test_chat_models as models_tests
from src.utils.i18n import InputError, error_message

_STATIC = Path(__file__).parent.parent.parent / "src" / "web" / "static"
_AUDIO = {
    "modality": "audio", "name": "voice.webm", "mime_type": "audio/webm;codecs=opus", "format": "webm",
    "data_url": "data:audio/webm;base64," + "QUJD" * 12,
}


class VoiceMessageServiceTests(models_tests.ModelFixture):
    def _stored_data_url(self, entry: dict) -> str:
        """The file of a turn's media entry as the page would get it: read back from the chat's media folder."""
        return self.service._media_data_url(self.service._conversations("user-one", "agent-one"), self.chat, entry).replace(
            "audio/webm;codecs=opus", "audio/webm")
    def _send_audio(self, transcript: str):
        resolved = Mock(provider_name="openrouter", api_key="test")
        transcriber = Mock()
        transcriber.transcribe.return_value = transcript
        with patch("src.service.chat.load_agent", return_value=resolved), \
                patch("src.service.chat.OpenRouterProvider", return_value=transcriber):
            return list(self.service.send("user-one", "agent-one", self.chat, "", attachments=[dict(_AUDIO)]))

    def test_audio_stays_on_the_turn_so_it_can_be_played_back(self) -> None:
        self._send_audio("Hello there")
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertIn("Hello there", turn["content"])
        [entry] = turn["media"]
        self.assertEqual({k: v for k, v in entry.items() if k != "ref"}, {
            "name": "voice.webm", "modality": "audio", "mime_type": "audio/webm;codecs=opus",
            "size": 36, "transcript": "Hello there",
        })
        self.assertEqual(self._stored_data_url(entry), _AUDIO["data_url"])

    def test_the_recorded_length_is_kept_on_the_turn_and_read_back(self) -> None:
        resolved = Mock(provider_name="openrouter", api_key="test")
        transcriber = Mock()
        transcriber.transcribe.return_value = "Hello"
        with patch("src.service.chat.load_agent", return_value=resolved), \
                patch("src.service.chat.OpenRouterProvider", return_value=transcriber):
            list(self.service.send("user-one", "agent-one", self.chat, "", attachments=[dict(_AUDIO, duration_seconds=4.567)]))
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertEqual(turn["media"][0]["duration_seconds"], 4.57)

    def test_a_turn_stored_without_a_length_still_reads_back(self) -> None:
        self._send_audio("Hello there")  # no duration_seconds: as every chat saved before the player existed
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertNotIn("duration_seconds", turn["media"][0])

    def test_transcript_survives_reloading_the_chat(self) -> None:
        self._send_audio("Hola qué tal")
        reloaded = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertEqual(reloaded["media"][0]["transcript"], "Hola qué tal")

    def test_transcript_event_comes_before_the_reply(self) -> None:
        events = self._send_audio("Hello there")
        heard = [e for e in events if e.kind == "transcript"]
        self.assertEqual([e.data for e in heard], [{"transcripts": ["Hello there"]}])
        self.assertEqual(events[0].kind, "transcript")

    def test_uploads_event_names_the_stored_copy_of_each_file_in_send_order(self) -> None:
        events = self._send_audio("Hello there")
        stored = [e.data["uploads"] for e in events if e.kind == "uploads"]
        self.assertEqual(len(stored), 1)
        self.assertEqual(len(stored[0]), 1)
        entry = stored[0][0]
        self.assertEqual((entry["name"], entry["modality"]), ("voice.webm", "audio"))
        self.assertTrue(entry["file"].endswith("voice.webm"))
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertIn(f"uploads:{self.chat}/{entry['file']})", turn["content"])  # the same file the saved turn points at

    def test_no_uploads_event_without_attachments(self) -> None:
        resolved = Mock(provider_name="openrouter", api_key="test")
        with patch("src.service.chat.load_agent", return_value=resolved):
            events = list(self.service.send("user-one", "agent-one", self.chat, "hi"))
        self.assertEqual([e for e in events if e.kind == "uploads"], [])

    def test_editing_a_voice_message_keeps_recording_and_transcript(self) -> None:
        self._send_audio("Hello there")
        resolved = Mock(provider_name="openrouter", api_key="test")
        with patch("src.service.chat.load_agent", return_value=resolved):
            events = list(self.service.send("user-one", "agent-one", self.chat, "and more", rewind_to=0))
        self.assertEqual([e for e in events if e.kind == "transcript"], [])  # nothing is transcribed again
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertEqual(turn["content"], "and more\n\n[AUDIO] Audio transcription:\nHello there")
        self.assertEqual([m["transcript"] for m in turn["media"]], ["Hello there"])

    def _edit(self, text: str, recordings):
        resolved = Mock(provider_name="openrouter", api_key="test")
        with patch("src.service.chat.load_agent", return_value=resolved):
            list(self.service.send("user-one", "agent-one", self.chat, text, rewind_to=0, recordings=recordings))
        return self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]

    def test_editing_the_heard_text_changes_what_the_model_and_the_page_get(self) -> None:
        self._send_audio("Hello there")
        turn = self._edit("and more", ["Hello, Alex"])
        self.assertEqual(turn["content"], "and more\n\n[AUDIO] Audio transcription:\nHello, Alex")
        self.assertEqual([m["transcript"] for m in turn["media"]], ["Hello, Alex"])
        self.assertNotIn("data_url", turn["media"][0])
        self.assertEqual(self._stored_data_url(turn["media"][0]), _AUDIO["data_url"])

    def test_heard_text_edited_inside_the_message_leaves_a_plain_player(self) -> None:
        self._send_audio("Hello there")
        resolved = Mock(provider_name="openrouter", api_key="test")
        with patch("src.service.chat.load_agent", return_value=resolved):
            list(self.service.send("user-one", "agent-one", self.chat, "mine\n\nHello, Alex", rewind_to=0,
                                   recordings=["Hello there"], transcripts_in_text=True))
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertEqual(turn["content"], "mine\n\nHello, Alex")  # nothing appended
        self.assertEqual(len(turn["media"]), 1)
        self.assertNotIn("transcript", turn["media"][0])

    def test_removing_a_recording_drops_it_and_its_text(self) -> None:
        self._send_audio("Hello there")
        turn = self._edit("just text", [None])
        self.assertEqual(turn["content"], "just text")
        self.assertEqual(turn.get("media") or [], [])

    def test_a_blank_heard_text_keeps_a_plain_player(self) -> None:
        self._send_audio("Hello there")
        turn = self._edit("just text", [""])
        self.assertEqual(turn["content"], "just text")
        self.assertEqual(len(turn["media"]), 1)
        self.assertNotIn("transcript", turn["media"][0])

    def test_removing_the_only_recording_of_an_empty_message_is_refused(self) -> None:
        self._send_audio("Hello there")
        before = self.service.get_chat("user-one", "agent-one", self.chat)["messages"]
        resolved = Mock(provider_name="openrouter", api_key="test")
        with patch("src.service.chat.load_agent", return_value=resolved), self.assertRaises(InputError):
            self.service.send("user-one", "agent-one", self.chat, "", rewind_to=0, recordings=[None])
        self.assertEqual(self.service.get_chat("user-one", "agent-one", self.chat)["messages"], before)

    def test_empty_transcription_gives_a_clear_error_and_logs_it(self) -> None:
        with self.assertLogs("recall.service", level="WARNING") as logs:
            with self.assertRaises(InputError) as caught:
                self._send_audio("")
        self.assertTrue(error_message("es", caught.exception).startswith("No se ha detectado voz en «voice.webm»."))
        self.assertIn("returned no text", logs.output[0])
        self.assertIn("webm", logs.output[0])
        self.assertEqual(self.service.get_chat("user-one", "agent-one", self.chat)["messages"], [])

    def test_successful_transcription_is_logged_with_format_and_size(self) -> None:
        with self.assertLogs("recall.service", level="INFO") as logs:
            self._send_audio("Hello")
        line = next(l for l in logs.output if "transcribed audio" in l)
        self.assertIn("format=webm", line)
        self.assertIn("36 bytes", line)
        self.assertIn("5 characters", line)


class SentPdfServiceTests(models_tests.ModelFixture):
    def _stored_data_url(self, entry: dict) -> str:
        """The file of a turn's media entry as the page would get it: read back from the chat's media folder."""
        return self.service._media_data_url(self.service._conversations("user-one", "agent-one"), self.chat, entry).replace(
            "audio/webm;codecs=opus", "audio/webm")
    _PDF = {
        "modality": "document", "name": "informe.pdf", "mime_type": "application/pdf", "format": "pdf",
        "data_url": "data:application/pdf;base64," + "QUJD" * 12,
    }

    def _send_pdf(self, **extra):
        with patch("src.service.chat.extract_pdf_text") as extract:
            extract.return_value.render.return_value = "page text"
            return list(self.service.send("user-one", "agent-one", self.chat, "mira", attachments=[dict(self._PDF)], **extra))

    def test_sent_pdf_stays_on_the_turn_so_it_can_be_opened_again(self) -> None:
        self._send_pdf()
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertIn("page text", turn["content"])  # the model still gets the text
        [entry] = turn["media"]
        self.assertEqual({k: v for k, v in entry.items() if k != "ref"}, {
            "name": "informe.pdf", "modality": "document", "mime_type": "application/pdf", "size": 36,
        })
        self.assertEqual(self._stored_data_url(entry), self._PDF["data_url"])

    def test_editing_the_message_keeps_the_pdf(self) -> None:
        self._send_pdf()
        with patch("src.service.chat.extract_pdf_text") as extract:
            extract.return_value.render.return_value = "page text"
            list(self.service.send("user-one", "agent-one", self.chat, "mira otra vez", rewind_to=0))
        turn = self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]
        self.assertEqual([m["name"] for m in turn["media"]], ["informe.pdf"])


class WebMediaStaticTests(unittest.TestCase):
    def test_attachments_play_in_the_message_and_recording_shows_the_time(self) -> None:
        script = (_STATIC / "app.js").read_text(encoding="utf-8")
        html = (_STATIC / "index.html").read_text(encoding="utf-8")
        style = (_STATIC / "style.css").read_text(encoding="utf-8")
        self.assertIn("function attachmentView", script)
        self.assertIn("media.controls = true", script)
        self.assertIn("m.media", script)
        self.assertIn('id="mic-time"', html)
        self.assertIn('$("mic-time").textContent = time', script)
        self.assertIn(".mic-time", style)
        self.assertIn('$("input").addEventListener("paste"', script)
        self.assertIn("async function addFiles", script)


if __name__ == "__main__":
    unittest.main()


class AgentFilesPlacementTests(unittest.TestCase):
    def test_the_agent_files_box_stays_last_in_the_turn(self) -> None:
        script = (_STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("function renderAgentFiles", script)
        self.assertIn("el.lastElementChild !== agentFilesBox", script)
        self.assertIn("view.agentFiles(m.media)", script)


class VoiceEditAndMeterStaticTests(unittest.TestCase):
    def test_edit_form_lists_recordings_and_the_recorder_shows_a_level_meter(self) -> None:
        script = (_STATIC / "app.js").read_text(encoding="utf-8")
        html = (_STATIC / "index.html").read_text(encoding="utf-8")
        style = (_STATIC / "style.css").read_text(encoding="utf-8")
        self.assertIn("msg-edit-recording", script)
        self.assertIn("recordings", script)
        self.assertIn("createAnalyser", script)
        self.assertIn('id="mic-level"', html)
        self.assertIn(".mic-level", style)
        self.assertNotIn("font-size: .85em; white-space: pre-wrap", style)  # the heard text is normal-sized


class SavedOriginalsTests(models_tests.ModelFixture):
    _PDF = SentPdfServiceTests._PDF

    def _context_text(self) -> str:
        return str(self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]["content"])

    def test_pdf_original_is_kept_and_the_model_is_told_where(self) -> None:
        with patch("src.service.chat.extract_pdf_text") as extract:
            extract.return_value.render.return_value = "page text"
            list(self.service.send("user-one", "agent-one", self.chat, "mira", attachments=[dict(self._PDF)]))
        folder = self.root / "uploads-data" / "user-one" / ".uploads" / self.chat
        [saved] = list(folder.iterdir())
        self.assertTrue(saved.name.endswith("-informe.pdf"))
        self.assertEqual(saved.read_bytes(), b"ABC" * 12)  # the bytes as sent, not the extracted text
        text = self._context_text()
        self.assertIn(str(saved.resolve()), text)
        self.assertIn(f"uploads:{self.chat}/{saved.name}", text)
        self.assertIn("page text", text)

    def test_edit_without_new_files_does_not_save_again(self) -> None:
        with patch("src.service.chat.extract_pdf_text") as extract:
            extract.return_value.render.return_value = "page text"
            list(self.service.send("user-one", "agent-one", self.chat, "mira", attachments=[dict(self._PDF)]))
            list(self.service.send("user-one", "agent-one", self.chat, "otra vez", rewind_to=0))
        folder = self.root / "uploads-data" / "user-one" / ".uploads" / self.chat
        self.assertEqual(len(list(folder.iterdir())), 1)


class EditAttachmentsServiceTests(models_tests.ModelFixture):
    _PDF = SentPdfServiceTests._PDF
    _PNG = {"modality": "image", "name": "a.png", "mime_type": "image/png", "format": "png",
            "data_url": "data:image/png;base64," + "QUJD" * 12}
    _PNG2 = {**_PNG, "name": "b.png", "data_url": "data:image/png;base64," + "REVG" * 12}

    def _send(self, text, attachments, **kw):
        resolved = Mock(provider_name="openrouter", api_key="test")
        provider = self.providers[("user-one", "agent-one")]
        provider.supported_modalities.return_value = {"image"}  # the shared fake reply cannot read list content

        def respond(*args, **kwargs):
            yield "content", "ok"
            yield {"usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        provider.invoke.side_effect = respond
        with patch("src.service.chat.load_agent", return_value=resolved), \
                patch("src.service.chat.extract_pdf_text") as extract:
            extract.return_value.render.return_value = "page text"
            list(self.service.send("user-one", "agent-one", self.chat, text, attachments=attachments, **kw))
        return self.service.get_chat("user-one", "agent-one", self.chat)["messages"][0]

    @staticmethod
    def _images(turn):
        return [p for p in turn["content"] if isinstance(p, dict) and p.get("type") == "image_url"]

    def test_a_dropped_image_is_removed_and_the_other_stays(self) -> None:
        self._send("two", [dict(self._PNG), dict(self._PNG2)])
        turn = self._send("two", [], rewind_to=0, drop_attachments=[{"modality": "image", "index": 0}])
        [image] = self._images(turn)
        self.assertEqual(image["image_url"]["url"], self._PNG2["data_url"])

    def test_a_new_file_is_added_to_the_ones_already_there(self) -> None:
        self._send("one", [dict(self._PNG)])
        turn = self._send("one", [dict(self._PNG2)], rewind_to=0)
        self.assertEqual([i["image_url"]["url"] for i in self._images(turn)],
                         [self._PNG["data_url"], self._PNG2["data_url"]])

    def test_a_dropped_pdf_is_gone_from_the_message_and_the_model_text(self) -> None:
        self._send("mira", [dict(self._PDF)])
        turn = self._send("mira", [], rewind_to=0, drop_attachments=[{"modality": "document", "index": 0}])
        self.assertEqual(turn.get("media") or [], [])
        self.assertNotIn("page text", str(turn["content"]))

    def test_a_kept_pdf_is_read_again_after_adding_an_image(self) -> None:
        self._send("mira", [dict(self._PDF)])
        turn = self._send("mira", [dict(self._PNG)], rewind_to=0)
        self.assertEqual([m["name"] for m in turn["media"]], ["informe.pdf"])
        self.assertIn("page text", str(turn["content"]))
        self.assertEqual(len(self._images(turn)), 1)

    def test_dropping_everything_with_no_text_is_refused(self) -> None:
        self._send("", [dict(self._PNG)])
        with self.assertRaises(Exception):
            self._send("", [], rewind_to=0, drop_attachments=[{"modality": "image", "index": 0}])


class EditAttachmentsStaticTests(unittest.TestCase):
    def test_edit_form_removes_and_adds_files(self) -> None:
        script = (_STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("drop_attachments", script)
        self.assertIn("readValidFiles", script)
        self.assertIn('tr("Add file")', script)
