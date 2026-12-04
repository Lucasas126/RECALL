from __future__ import annotations

import threading
import unittest
from unittest.mock import patch

from src.service.voice_transcripts import VoiceTranscripts, VoiceTranscriptsFull, audio_digest

A = ("user-a", "user-a", "atlas")
B = ("user-b", "user-b", "atlas")
SETTINGS = ("openai/whisper", "", False)


class VoiceTranscriptsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = VoiceTranscripts()
        self.addCleanup(self.store.close)

    def _wait(self, scope, key) -> dict:
        for _ in range(200):
            status = self.store.status(scope, key)
            if status["status"] != "pending":
                return status
            threading.Event().wait(0.01)
        self.fail("transcription never finished")

    def test_start_status_and_take_once(self) -> None:
        key = self.store.start(A, audio_digest(b"x"), SETTINGS, lambda: " heard ")
        self.assertEqual(self._wait(A, key), {"id": key, "status": "done", "text": "heard"})
        self.assertEqual(self.store.take(A, key, audio_digest(b"x"), SETTINGS), "heard")
        self.assertIsNone(self.store.take(A, key, audio_digest(b"x"), SETTINGS), "a result is used once")
        self.assertIsNone(self.store.status(A, key))

    def test_pending_then_take_waits(self) -> None:
        release = threading.Event()
        key = self.store.start(A, "d", SETTINGS, lambda: release.wait(5) and "late")
        self.assertEqual(self.store.status(A, key)["status"], "pending")
        threading.Timer(0.05, release.set).start()
        self.assertEqual(self.store.take(A, key, "d", SETTINGS), "late")

    def test_failed_and_empty_results_are_failed_and_not_used(self) -> None:
        def boom() -> str:
            raise RuntimeError("provider down")
        bad = self.store.start(A, "d", SETTINGS, boom)
        empty = self.store.start(A, "d", SETTINGS, lambda: "  ")
        self.assertEqual(self._wait(A, bad)["status"], "failed")
        self.assertEqual(self._wait(A, empty)["status"], "failed")
        self.assertIsNone(self.store.take(A, bad, "d", SETTINGS))
        self.assertIsNone(self.store.take(A, empty, "d", SETTINGS))

    def test_other_users_cannot_see_take_or_discard(self) -> None:
        key = self.store.start(A, "d", SETTINGS, lambda: "mine")
        self.assertIsNone(self.store.status(B, key))
        self.assertFalse(self.store.discard(B, key))
        self.assertIsNone(self.store.take(B, key, "d", SETTINGS))
        self.assertIsNone(self.store.status(("user-a", "user-a", "other-agent"), key))
        self.assertEqual(self.store.take(A, key, "d", SETTINGS), "mine", "still there for its owner")

    def test_other_audio_or_settings_are_not_reused(self) -> None:
        key = self.store.start(A, "d", SETTINGS, lambda: "text")
        self.assertIsNone(self.store.take(A, key, "other", SETTINGS))
        key = self.store.start(A, "d", SETTINGS, lambda: "text")
        self.assertIsNone(self.store.take(A, key, "d", ("other/model", "", False)))

    def test_discard_forgets(self) -> None:
        key = self.store.start(A, "d", SETTINGS, lambda: "text")
        self.assertTrue(self.store.discard(A, key))
        self.assertIsNone(self.store.status(A, key))
        self.assertIsNone(self.store.take(A, key, "d", SETTINGS))

    def test_entries_expire(self) -> None:
        clock = [0.0]
        with patch("src.service.voice_transcripts.monotonic", side_effect=lambda: clock[0]):
            key = self.store.start(A, "d", SETTINGS, lambda: "text")
            clock[0] = VoiceTranscripts.TTL + 1
            self.assertIsNone(self.store.status(A, key))
            self.assertIsNone(self.store.take(A, key, "d", SETTINGS))

    def test_size_cap_per_user_evicts_finished_and_refuses_running(self) -> None:
        keys = [self.store.start(A, "d", SETTINGS, lambda: "t") for _ in range(VoiceTranscripts.MAX_PER_USER)]
        for key in keys:
            self._wait(A, key)
        newest = self.store.start(A, "d", SETTINGS, lambda: "t")  # the oldest finished one makes room
        self.assertIsNone(self.store.status(A, keys[0]))
        self.assertIsNotNone(self.store.status(A, newest))
        release = threading.Event()
        self.addCleanup(release.set)
        store = VoiceTranscripts(workers=VoiceTranscripts.MAX_PER_USER)
        self.addCleanup(store.close)
        for _ in range(VoiceTranscripts.MAX_PER_USER):
            store.start(A, "d", SETTINGS, lambda: release.wait(5) and "t")
        with self.assertRaises(VoiceTranscriptsFull):
            store.start(A, "d", SETTINGS, lambda: "t")
        store.start(B, "d", SETTINGS, lambda: "t")  # another person is not affected


if __name__ == "__main__":
    unittest.main()
