from __future__ import annotations

import base64
import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from src.core.sources.conversations import ConversationsSource
from src.utils.chat_media import MEDIA_DIR, MIGRATED_MARKER, migrate_chat, migrate_data_dir
from src.utils.i18n import InputError
from src.web.app import create_app
from tests.support.auth_helpers import login
from tests.tasks.test_service_steering import SteeringFixture

PDF = b"%PDF-1.4 fake pdf bytes"
WAV = b"RIFF0000WAVEfmt " * 8


def _url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _entry(name: str, modality: str, mime: str, data: bytes) -> dict:
    return {"name": name, "modality": modality, "mime_type": mime, "data_url": _url(mime, data)}


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.agent = Path(directory.name)
        self.source = ConversationsSource(self.agent / "conversations")
        self.chat = self.source.create()

    def _folder(self) -> Path:
        return self.agent / MEDIA_DIR / self.chat

    def test_new_turn_stores_a_reference_and_a_file(self) -> None:
        turn = self.source.append(self.chat, "user", "hi", media=[_entry("a.pdf", "document", "application/pdf", PDF)])
        entry = turn["media"][0]
        self.assertNotIn("data_url", entry)
        self.assertEqual((entry["name"], entry["modality"], entry["mime_type"], entry["size"]), ("a.pdf", "document", "application/pdf", len(PDF)))
        self.assertTrue(entry["ref"].endswith(".pdf"))
        self.assertEqual((self._folder() / entry["ref"]).read_bytes(), PDF)
        stored = json.loads((self.agent / "conversations" / f"{self.chat}.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(stored["media"], [entry])
        self.assertEqual(self.source.load(self.chat)[0]["media"], [entry])

    def test_same_bytes_are_stored_once_and_other_media_shapes_pass(self) -> None:
        card = {"type": "file_card", "name": "x"}
        turn = self.source.append(self.chat, "assistant", "ok", media=[
            _entry("a.pdf", "document", "application/pdf", PDF), _entry("b.pdf", "document", "application/pdf", PDF), card,
        ])
        self.assertEqual(turn["media"][0]["ref"], turn["media"][1]["ref"])
        self.assertEqual(len(list(self._folder().iterdir())), 1)
        self.assertEqual(turn["media"][2], card)

    def test_undecodable_data_is_kept_inline(self) -> None:
        bad = {"name": "x", "modality": "audio", "mime_type": "audio/wav", "data_url": "data:audio/wav;base64,@@@"}
        turn = self.source.append(self.chat, "user", "hi", media=[bad])
        self.assertEqual(turn["media"], [bad])

    def test_unknown_types_are_stored_as_bin(self) -> None:
        turn = self.source.append(self.chat, "assistant", "ok", media=[_entry("p.html", "document", "text/html", b"<script>")])
        self.assertTrue(turn["media"][0]["ref"].endswith(".bin"))

    def test_both_shapes_give_the_bytes_back(self) -> None:
        inline = _entry("a.wav", "audio", "audio/wav", WAV)
        ref = self.source.append(self.chat, "user", "hi", media=[inline])["media"][0]
        self.assertEqual(self.source.media.data_url(self.chat, inline), inline["data_url"])
        self.assertEqual(self.source.media.data_url(self.chat, ref), inline["data_url"])

    def test_path_only_accepts_names_of_the_chat_folder(self) -> None:
        ref = self.source.append(self.chat, "user", "hi", media=[_entry("a.pdf", "document", "application/pdf", PDF)])["media"][0]["ref"]
        other = self.source.create()
        for name in ("../" + ref, f"{self.chat}/{ref}", "..", ref + "/", "x.pdf", ""):
            with self.assertRaises(FileNotFoundError):
                self.source.media.path(self.chat, name)
        with self.assertRaises(FileNotFoundError):
            self.source.media.path(other, ref)
        with self.assertRaises(FileNotFoundError):
            self.source.media.path("../x", ref)

    def test_the_media_folder_is_not_a_source_file(self) -> None:
        self.source.append(self.chat, "user", "hi", media=[_entry("a.pdf", "document", "application/pdf", PDF)])
        self.assertFalse([rel for rel in self.source.walk() if MEDIA_DIR in rel or rel.endswith((".pdf", ".bak-media"))])

    def test_delete_chat_removes_the_folder_but_a_rewind_keeps_it(self) -> None:
        self.source.append(self.chat, "user", "one")
        self.source.append(self.chat, "assistant", "r")
        self.source.append(self.chat, "user", "two", media=[_entry("a.pdf", "document", "application/pdf", PDF)])
        self.source.truncate_from(self.chat, 2)
        self.assertEqual(len(list(self._folder().iterdir())), 1)
        sidecar = json.loads((self.agent / "conversations" / f"{self.chat}.removed.json").read_text(encoding="utf-8"))
        ref = sidecar[0]["turns"][0]["media"][0]["ref"]
        self.assertEqual((self._folder() / ref).read_bytes(), PDF)
        self.source.delete_chat(self.chat)
        self.assertFalse(self._folder().exists())

    def test_pruning_an_empty_chat_removes_nothing_else(self) -> None:
        keep = self.source.create()
        self.source.append(keep, "user", "x", media=[_entry("a.pdf", "document", "application/pdf", PDF)])
        self.source.prune_empty()
        self.assertTrue((self.agent / MEDIA_DIR / keep).is_dir())


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.agent = self.data / "user-a" / "example_agent"
        self.source = ConversationsSource(self.agent / "conversations")
        self.chat = self.source.create()
        self.path = self.agent / "conversations" / f"{self.chat}.jsonl"
        lines = [
            {"role": "user", "content": "hi", "media": [_entry("a.wav", "audio", "audio/wav", WAV), {"name": "t.csv", "modality": "data", "mime_type": "text/csv"}]},
            {"role": "assistant", "content": "ok"},
            {"role": "assistant", "content": "files", "media": [_entry("b.pdf", "document", "application/pdf", PDF)]},
        ]
        self.path.write_text("".join(json.dumps(t) + "\n" for t in lines), encoding="utf-8")
        (self.agent / "conversations" / f"{self.chat}.removed.json").write_text(
            json.dumps([{"removed_at": "x", "turns": [lines[0]]}]) + "\n", encoding="utf-8")
        self.original = self.path.read_text(encoding="utf-8")

    def test_moves_inline_files_keeps_a_backup_and_is_idempotent(self) -> None:
        moved = migrate_chat(self.source, self.chat)
        self.assertEqual(moved, len(WAV) * 2 + len(PDF))  # the sidecar's copy of the first turn too (same bytes, one file)
        turns = self.source.load(self.chat)
        self.assertNotIn("data_url", self.path.read_text(encoding="utf-8"))
        self.assertEqual(turns[0]["media"][0]["size"], len(WAV))
        self.assertEqual(turns[0]["media"][1], {"name": "t.csv", "modality": "data", "mime_type": "text/csv"})
        self.assertEqual(self.source.media.read(self.chat, turns[2]["media"][0]["ref"]), PDF)
        self.assertEqual((self.path.with_name(self.path.name + ".bak-media")).read_text(encoding="utf-8"), self.original)
        self.assertEqual(len(list((self.agent / MEDIA_DIR / self.chat).iterdir())), 2)
        before = self.path.read_text(encoding="utf-8")
        self.assertEqual(migrate_chat(self.source, self.chat), 0)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)
        self.assertEqual((self.path.with_name(self.path.name + ".bak-media")).read_text(encoding="utf-8"), self.original)
        self.assertEqual(self.source.chats(), [self.chat])  # the backup is not a chat

    def test_data_dir_run_writes_the_marker_once_and_skips_busy_chats(self) -> None:
        totals = migrate_data_dir(self.data, skip=lambda *_: True)
        self.assertEqual((totals["skipped"], totals["bytes"]), (1, 0))
        self.assertFalse((self.agent / MEDIA_DIR / MIGRATED_MARKER).exists())
        self.assertIn("data_url", self.path.read_text(encoding="utf-8"))
        totals = migrate_data_dir(self.data)
        self.assertEqual((totals["chats"], totals["files"]), (1, 2))
        self.assertTrue((self.agent / MEDIA_DIR / MIGRATED_MARKER).exists())
        self.assertEqual(migrate_data_dir(self.data)["agents"], 0)
        self.assertEqual(migrate_data_dir(self.data, force=True)["bytes"], 0)

    def test_a_turn_appended_during_the_rewrite_is_not_lost(self) -> None:
        done = threading.Thread(target=migrate_chat, args=(self.source, self.chat))
        done.start()
        self.source.append(self.chat, "user", "late")
        done.join(10)
        self.assertEqual(self.source.load(self.chat)[-1]["content"], "late")


class ServiceTests(SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        self.client = TestClient(create_app(self.service))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        login(self.client, "user-one")
        self.source = self.sources[("user-one", "agent-one")]
        self.ref = self.source.append(self.chat, "user", "hi", media=[_entry("a.wav", "audio", "audio/wav", WAV)])["media"][0]["ref"]
        self.url = f"/api/agents/agent-one/chats/{self.chat}/media/{self.ref}"

    def test_route_serves_the_bytes_with_the_type_and_private_cache(self) -> None:
        reply = self.client.get(self.url)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.content, WAV)
        self.assertEqual(reply.headers["content-type"], "audio/wav")
        self.assertIn("private", reply.headers["cache-control"])

    def test_route_refuses_other_users_chats_and_traversal(self) -> None:
        other = TestClient(create_app(self.service))
        login(other, "user-two")
        self.assertEqual(other.get(self.url).status_code, 404)
        self.assertEqual(TestClient(create_app(self.service)).get(self.url).status_code, 401)
        other_chat = self.service.create_chat("user-one", "agent-one")["id"]
        self.assertEqual(self.client.get(f"/api/agents/agent-one/chats/{other_chat}/media/{self.ref}").status_code, 404)
        for name in ("..%2F..%2Fconversations%2F" + self.chat + ".jsonl", "x.wav", "%2E%2E"):
            self.assertEqual(self.client.get(f"/api/agents/agent-one/chats/{self.chat}/media/{name}").status_code, 404)

    def test_a_chat_with_media_is_listed_and_read_with_references(self) -> None:
        message = self.client.get(f"/api/agents/agent-one/chats/{self.chat}").json()["messages"][0]
        self.assertEqual(message["media"][0]["ref"], self.ref)
        self.assertNotIn("data_url", message["media"][0])

    def test_resend_gets_the_bytes_back_from_a_reference_or_an_inline_entry(self) -> None:
        entry = {"name": "a.pdf", "modality": "document", "mime_type": "application/pdf"}
        ref = self.source.media.save(self.chat, PDF, "application/pdf")
        url = self.service._media_data_url(self.source, self.chat, {**entry, "ref": ref})
        self.assertEqual(base64.b64decode(url.split(",", 1)[1]), PDF)
        self.assertEqual(self.service._media_data_url(self.source, self.chat, {**entry, "data_url": "data:x;base64,AA=="}), "data:x;base64,AA==")
        with self.assertRaises(InputError):
            self.service._media_data_url(self.source, self.chat, {**entry, "ref": "0" * 32 + ".pdf"})

    def test_deleting_the_chat_deletes_its_media(self) -> None:
        folder = self.source.root.parent / MEDIA_DIR / self.chat
        self.assertTrue(folder.is_dir())
        self.service.delete_chat("user-one", "agent-one", self.chat)
        self.assertFalse(folder.exists())


if __name__ == "__main__":
    unittest.main()


class AdminCommandTests(MigrationTests):
    def test_cli_migrates_and_prints_a_summary(self) -> None:
        from unittest.mock import patch

        from src.admin.users import main

        with patch("src.config.settings.DATA_DIR", self.data), patch("builtins.print") as printed:
            self.assertEqual(main(["chat-media", "migrate"]), 0)
        line = printed.call_args.args[0]
        self.assertIn("2 file(s)", line)
        self.assertNotIn("data_url", self.path.read_text(encoding="utf-8"))
