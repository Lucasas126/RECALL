from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import threading
from unittest.mock import Mock, patch

from src.core.sources.conversations import ChatMetadataError, ChatTask, ConversationsSource
from src.service.chat import ChatService, UnknownAgent, UnknownChat, UnknownQueueItem, _EarlyTranscripts
from src.utils.i18n import InputError
from tests.tasks.test_service_steering import SteeringFixture


def attachment(name: str) -> dict:
    data = base64.b64encode(name.encode()).decode()
    return {"name": name, "modality": "image", "mime_type": "image/png", "format": "png",
            "data_url": f"data:image/png;base64,{data}"}


class MessageQueueTests(SteeringFixture):
    @property
    def key(self) -> tuple[str, str, str]:
        return "user-one", "agent-one", self.chat

    @property
    def source(self) -> ConversationsSource:
        return self.sources[self.key[:2]]

    def _blocked_reply(self):
        started, release = self._gate("Original")
        events = self._send("Original")
        self.assertTrue(started.wait(2))
        return events, release

    def _texts(self) -> list:
        return [t["content"] for t in self.source.load(self.chat) if t["role"] == "user"]

    def test_idle_sends_without_creating_a_sidecar(self) -> None:
        self.assertEqual(self.service.queue_add(*self.key, "Hello"), {"status": "sent"})
        self._finish_workers()
        self.assertEqual(self._texts(), ["Hello"])
        self.assertEqual(self.service.queue_list(*self.key), {"items": []})
        self.assertFalse(self.source.has_queue(self.chat))

    def test_auto_drain_merges_once_in_order_and_is_followable(self) -> None:
        events, release = self._blocked_reply()
        one, two = attachment("first.png"), attachment("second.png")
        started, finish = self._gate("Second\n\nThird")
        provider = self.providers[self.key[:2]]
        provider.supported_modalities.return_value = {"image"}
        normal = provider.invoke.side_effect

        def respond(messages, model, **kwargs):
            last = messages[-1]["content"]
            if isinstance(last, list):
                started.set()
                if not finish.wait(3):
                    raise RuntimeError("batch was not released")
                yield "content", "Merged reply"
            else:
                yield from normal(messages, model, **kwargs)

        provider.invoke.side_effect = respond
        changes, unsubscribe = self.service.watch(*self.key)
        self.addCleanup(unsubscribe)
        self.service.queue_add(*self.key, "Second", [one])
        self.service.queue_add(*self.key, "Third", [two])
        self.service.queue_add(*self.key, "Fourth")
        self.assertEqual([changes.get_nowait() for _ in range(3)], ["queue"] * 3)
        self.assertFalse(self.calls[self.key[:2]][0]["cancellation"].is_cancelled())
        self.assertFalse(self.service._uploads.folder(self.key[0]).exists())
        release.set()
        self.assertNotIn("interrupted", [event.kind for event in events])
        self.assertTrue(started.wait(2))
        self.assertFalse(self.source.has_queue(self.chat))
        follow = self.service.follow(*self.key)
        self.assertIsNotNone(follow)
        finish.set()
        self.assertEqual([event.text for event in follow if event.kind == "text"], ["Merged reply"])
        self._finish_workers()
        original, merged = self._texts()
        self.assertEqual(original, "Original")
        self.assertTrue(merged[0]["text"].startswith("Second\n\nThird\n\nFourth\n\n"))
        self.assertEqual([p["image_url"]["url"] for p in merged[1:]], [one["data_url"], two["data_url"]])
        self.assertEqual(len(list((self.service._uploads.folder(self.key[0]) / self.chat).iterdir())), 2)

    def test_a_queued_message_joins_the_running_reply_at_the_boundary(self) -> None:
        started, release = self._gate("Original")
        events = self.service.send(*self.key[:2], self.chat, "Original", stream=True, channel="web")
        self.assertTrue(started.wait(2))
        self.service.queue_add(*self.key, "Second", author="user-one")
        self.service.queue_add(*self.key, "Third")
        release.set()
        kinds = [event.kind for event in events]
        self._finish_workers()
        self.assertEqual(kinds.count("queue_injected"), 1)
        self.assertNotIn("interrupted", kinds)
        turns = self.source.load(self.chat)
        self.assertEqual([t["role"] for t in turns], ["user", "assistant", "user", "assistant"])
        self.assertEqual(turns[1]["content"], "PartialAnswer: Original")
        self.assertEqual(turns[2]["content"], "Second\n\nThird")
        self.assertEqual(turns[2]["channel"], "web")
        self.assertEqual(turns[2]["author"], "user-one")
        self.assertEqual(sum(1 for t in turns if t.get("_queue_ids")), 1)
        self.assertFalse(self.source.has_queue(self.chat))
        self.assertEqual(len(self.calls[self.key[:2]]), 2)  # one more model call in the same reply

    def test_the_injection_event_carries_the_stored_turn_media_and_index(self) -> None:
        started, release = self._gate("Original")
        events = self.service.send(*self.key[:2], self.chat, "Original", stream=True, channel="web")
        self.assertTrue(started.wait(2))
        self.providers[self.key[:2]].supported_modalities.return_value = {"audio"}
        transcriber = Mock()
        transcriber.transcribe.return_value = "What I said"
        load, provider = self._speech(transcriber)
        changes, unsubscribe = self.service.watch(*self.key)
        self.addCleanup(unsubscribe)
        with load, provider:
            self.service.queue_add(*self.key, "", [self._recording()])
            for _ in range(2):  # the add itself, then what was heard: the recording is ready before the boundary
                self.assertEqual(changes.get(timeout=3), "queue")
            release.set()
            injected = [event for event in events if event.kind == "queue_injected"]
            self._finish_workers()
        self.assertEqual(len(injected), 1)
        turns = self.source.load(self.chat)
        position = next(i for i, t in enumerate(turns) if t.get("_queue_ids"))
        self.assertEqual(injected[0].data["index"], position)
        stored = turns[position]["media"]
        self.assertEqual(injected[0].data["media"], stored)
        self.assertTrue(stored[0]["ref"])
        self.assertNotIn("data_url", stored[0])

    def test_reading_the_chat_while_the_reply_runs_returns_the_injected_turn_once(self) -> None:
        started, release = self._gate("Original")
        events = self.service.send(*self.key[:2], self.chat, "Original", stream=True, channel="web")
        self.assertTrue(started.wait(2))
        started, finish = self._gate("Second")
        self.service.queue_add(*self.key, "Second")
        release.set()
        self.assertTrue(started.wait(3))
        data = self.service.get_chat(*self.key[:2], self.chat)
        finish.set()
        self._finish_workers()
        self.assertTrue(data["chat"]["active"])
        injected = [m for m in data["messages"] if m["role"] == "user" and m["content"] == "Second"]
        self.assertEqual(len(injected), 1)
        self.assertIsInstance(injected[0]["index"], int)

    def _recording(self, name: str = "note.webm") -> dict:
        data = base64.b64encode(name.encode()).decode()
        return {"name": name, "modality": "audio", "mime_type": "audio/webm", "format": "webm",
                "data_url": f"data:audio/webm;base64,{data}"}

    def _speech(self, transcriber: Mock):
        resolved = Mock(provider_name="openrouter", api_key="test", require_zdr=False)
        return patch("src.service.chat.load_agent", return_value=resolved), \
            patch("src.service.chat.OpenRouterProvider", return_value=transcriber)

    def test_a_queued_recording_is_transcribed_while_it_waits_and_heard_once(self) -> None:
        events, release = self._blocked_reply()
        heard = threading.Event()
        transcriber = Mock()

        def transcribe(*args, **kwargs):
            heard.set()
            return "What I said"
        transcriber.transcribe.side_effect = transcribe
        load, provider = self._speech(transcriber)
        with load, provider:
            self.service.queue_add(*self.key, "", [self._recording()])
            self.assertTrue(heard.wait(3), "speech-to-text starts as soon as the message is queued")
            self.assertEqual(transcriber.transcribe.call_count, 1)
            release.set()
            self._finish_workers()
        self.assertEqual(transcriber.transcribe.call_count, 1, "the turn reuses what was heard while it waited")
        self.assertIn("What I said", self._texts()[-1])

    def test_a_queued_recording_shows_its_transcript_as_soon_as_it_is_heard(self) -> None:
        events, release = self._blocked_reply()
        transcriber = Mock()
        transcriber.transcribe.return_value = "What I said"
        load, provider = self._speech(transcriber)
        changes, unsubscribe = self.service.watch(*self.key)
        self.addCleanup(unsubscribe)
        with load, provider:
            self.service.queue_add(*self.key, "", [self._recording()])
            for _ in range(2):  # the add itself, then the transcript
                self.assertEqual(changes.get(timeout=3), "queue")
            shown = self.service.queue_list(*self.key)["items"][0]["attachments"][0]
            self.assertEqual(shown["transcript"], "What I said")
            release.set()
            self._finish_workers()
        self.assertEqual(transcriber.transcribe.call_count, 1)
        self.assertIn("What I said", self._texts()[-1])

    def test_a_failed_early_transcription_is_done_again_when_the_turn_is_sent(self) -> None:
        events, release = self._blocked_reply()
        transcriber = Mock()
        transcriber.transcribe.side_effect = [RuntimeError("provider down"), "Second try"]
        load, provider = self._speech(transcriber)
        with load, provider:
            self.service.queue_add(*self.key, "", [self._recording()])
            release.set()
            self._finish_workers()
        self.assertEqual(transcriber.transcribe.call_count, 2)
        self.assertIn("Second try", self._texts()[-1])

    def test_a_discarded_queued_recording_leaves_nothing_behind_for_long(self) -> None:
        early = _EarlyTranscripts()
        self.addCleanup(early.close)
        early.start("k", lambda: "text")
        self.assertEqual(early.take("k"), "text")
        self.assertIsNone(early.take("k"), "a result is used once")
        clock = [0.0]
        with patch("src.service.chat.monotonic", side_effect=lambda: clock[0]):
            early.start("old", lambda: "x")
            clock[0] = _EarlyTranscripts.TTL + 1
            early.start("new", lambda: "y")  # the old entry has expired and is dropped
            self.assertNotIn("old", early._entries)
            self.assertIsNone(early.take("old"))
        for index in range(_EarlyTranscripts.MAX + 5):
            early.start(f"many-{index}", lambda: "z")
        self.assertLessEqual(len(early._entries), _EarlyTranscripts.MAX)

    def test_stop_keeps_queue_and_delete_removes_it(self) -> None:
        events, release = self._blocked_reply()
        self.service.queue_add(*self.key, "Later")
        self.service.stop_chat(*self.key)
        release.set()
        self.assertEqual(list(events)[-1].data["reason"], "stopped")
        self._finish_workers()
        self.assertEqual(self._texts(), ["Original"])
        self.assertEqual(self.service.queue_list(*self.key)["items"][0]["text"], "Later")
        self.service.delete_chat(*self.key)
        self.assertFalse(self.source.has_queue(self.chat))

    def test_edit_replaces_the_text_and_keeps_attachments(self) -> None:
        events, release = self._blocked_reply()
        item = self.service.queue_add(*self.key, "Old", [attachment("first.png")])["item"]
        items = self.service.queue_update(*self.key, item["id"], "New")["items"]
        self.assertEqual([i["text"] for i in items], ["New"])
        self.assertEqual(items[0]["attachments"][0]["name"], "first.png")
        with self.assertRaises(UnknownQueueItem):
            self.service.queue_update(*self.key, "missing", "x")
        self.service.stop_chat(*self.key)
        release.set()
        list(events)

    def test_a_held_queue_waits_for_the_edit_even_after_the_reply_ends(self) -> None:
        events, release = self._blocked_reply()
        item = self.service.queue_add(*self.key, "Later")["item"]
        self.assertEqual(self.service.queue_hold(*self.key, True), {"held": True})
        release.set()
        list(events)
        self._finish_workers()
        self.assertEqual(self._texts(), ["Original"])  # still waiting
        self.service.queue_update(*self.key, item["id"], "Edited")
        self.service.queue_hold(*self.key, False)
        self._finish_workers()
        self.assertEqual(self._texts(), ["Original", "Edited"])

    def test_a_message_queued_while_held_waits_even_if_idle(self) -> None:
        self.service.queue_hold(*self.key, True)
        self.assertEqual(self.service.queue_add(*self.key, "Wait")["status"], "queued")
        self.service.queue_hold(*self.key, False)
        self._finish_workers()
        self.assertEqual(self._texts(), ["Wait"])

    def test_a_hold_lapses_on_its_own(self) -> None:
        with patch("src.service.chat._QUEUE_HOLD_SECONDS", 0.05):
            self.service.queue_hold(*self.key, True)
            self.service.queue_add(*self.key, "Wait")
            for _ in range(100):
                if self._texts():
                    break
                threading.Event().wait(0.05)
        self._finish_workers()
        self.assertEqual(self._texts(), ["Wait"])

    def test_send_now_steers_and_uses_only_the_first_author(self) -> None:
        events, release = self._blocked_reply()
        self.service.queue_add(*self.key, "Second", author="user-one")
        self.service.queue_add(*self.key, "Third", author="user-two")
        reply = self.service.queue_send_now(*self.key)
        release.set()
        self.assertEqual(list(events)[-1].data["reason"], "replaced")
        self.assertTrue(any(event.kind == "text" for event in reply))
        self._finish_workers()
        self.assertEqual(self._texts(), ["Original", "Second\n\nThird"])
        turns = self.source.load(self.chat)
        self.assertEqual(turns[-2]["author"], "user-one")
        self.assertEqual(turns[-2]["channel"], "web")
        self.assertFalse(self.source.has_queue(self.chat))

    def test_rewind_does_not_discard_queue(self) -> None:
        events, release = self._blocked_reply()
        self.service.queue_add(*self.key, "Later")
        self.service.stop_chat(*self.key)
        release.set()
        list(events)
        started, finish = self._gate("Edit")
        reply = self.service.send(*self.key, "Edit", stream=True, rewind_to=0)
        self.assertTrue(started.wait(2))
        self.assertEqual(self.service.queue_list(*self.key)["items"][0]["text"], "Later")
        finish.set()
        list(reply)
        self._finish_workers()
        self.assertEqual(self._texts(), ["Edit", "Later"])

    def test_persistence_remove_and_startup_recovery(self) -> None:
        events, release = self._blocked_reply()
        removed = self.service.queue_add(*self.key, "Remove", [attachment("first.png")])["item"]
        self.service.queue_add(*self.key, "Recover")
        self.service.stop_chat(*self.key)
        release.set()
        list(events)
        self._finish_workers()
        fresh = ChatService(agent_factory=self._factory, origins={"web"})
        self.addCleanup(fresh.close)
        self.addCleanup(self._finish_workers, fresh)
        items = fresh.queue_list(*self.key)["items"]
        self.assertEqual(items[0], removed)
        self.assertEqual(items[0]["attachments"], [{"name": "first.png", "modality": "image",
                                                    "mime_type": "image/png", "size": 9}])
        self.assertIn("data_url", self.source.queue_items(self.chat)[0]["attachments"][0])
        with self.assertRaises(PermissionError):
            self.source.read(f"{self.chat}.queue.json")
        self.assertEqual([item["text"] for item in fresh.queue_remove(*self.key, removed["id"])["items"]], ["Recover"])
        (self.root / "config" / "user-one" / "user.yaml").touch()
        with patch.object(fresh._tasks, "recover"), patch.object(fresh._tasks, "start_poller"):
            fresh.start_task_poller()
        self._finish_workers(fresh)
        self.assertEqual(self._texts(), ["Original", "Recover"])
        self.assertFalse(self.source.has_queue(self.chat))

    def test_recovery_does_not_interrupt_an_active_reply(self) -> None:
        events, release = self._blocked_reply()
        self.service.queue_add(*self.key, "Later")
        (self.root / "config" / "user-one" / "user.yaml").touch()
        self.service.recover_message_queues()
        self.assertEqual(self._texts(), ["Original"])
        self.assertTrue(self.source.has_queue(self.chat))
        release.set()
        list(events)
        self._finish_workers()
        self.assertEqual(self._texts(), ["Original", "Later"])

    def test_already_committed_batch_is_not_replayed_after_a_crash(self) -> None:
        item, _ = self.source.queue_add(self.chat, "Saved", [])
        with patch.object(self.source, "_write_queue", side_effect=ChatMetadataError("simulated write failure")):
            self.source.append(self.chat, "user", "Saved", _queue_ids=[item["id"]])
        self.assertTrue(self.source.has_queue(self.chat))
        (self.root / "config" / "user-one" / "user.yaml").touch()
        self.service.recover_message_queues()
        self._finish_workers()
        self.assertEqual(self._texts(), ["Saved"])
        self.assertFalse(self.source.has_queue(self.chat))

    def test_errors(self) -> None:
        for chat in ("../bad", "missing", "invalid\n"):
            with self.assertRaises(UnknownChat):
                self.service.queue_list(*self.key[:2], chat)
        with self.assertRaises(UnknownAgent):
            self.service.queue_list(self.key[0], "missing", self.chat)
        with self.assertRaisesRegex(InputError, "message is empty"):
            self.service.queue_add(*self.key, "   ")
        with self.assertRaisesRegex(InputError, "commands"):
            self.service.queue_add(*self.key, "/compact")
        with self.assertRaises(UnknownQueueItem):
            self.service.queue_remove(*self.key, "missing")
        with self.assertRaisesRegex(InputError, "queue is empty"):
            self.service.queue_send_now(*self.key)
        task_chat = self.source.create(task=ChatTask(task_id="example-task", parent_agent_id=self.key[1],
                                                     parent_chat_id=self.chat))
        with self.assertRaisesRegex(InputError, "internal task chat"):
            self.service.queue_add(*self.key[:2], task_chat, "No")
        events, release = self._blocked_reply()
        with patch("src.service.chat._QUEUE_MAX_ATTACHMENT_CHARS", 70):
            self.service.queue_add(*self.key, "First", [attachment("first.png")])
            with self.assertRaisesRegex(InputError, "attachments are too large"):
                self.service.queue_add(*self.key, "Second", [attachment("second.png")])
        for i in range(19):
            self.service.queue_add(*self.key, str(i))
        with self.assertRaisesRegex(InputError, "queue is full"):
            self.service.queue_add(*self.key, "Overflow")
        self.service.stop_chat(*self.key)
        release.set()
        list(events)

    def test_source_concurrent_appends_and_remove_last(self) -> None:
        def add(i):
            return ConversationsSource(self.source.root).queue_add(self.chat, str(i), [])[0]["id"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = set(pool.map(add, range(16)))
        self.assertEqual({item["id"] for item in self.source.queue_items(self.chat)}, ids)
        self.assertEqual(self.source.prune_empty(), [])
        for item_id in ids:
            self.source.queue_remove(self.chat, item_id)
        self.assertFalse(self.source.has_queue(self.chat))


class ReplacedChatRaceTests(SteeringFixture):
    """An empty chat is protected from the empty-chat prune while a message is being sent to it."""

    @property
    def key(self) -> tuple[str, str, str]:
        return "user-one", "agent-one", self.chat

    @property
    def source(self) -> ConversationsSource:
        return self.sources[self.key[:2]]

    def _recording(self, name: str = "note.webm") -> dict:
        return MessageQueueTests._recording(self, name)

    def _speech(self, transcriber: Mock):
        return MessageQueueTests._speech(self, transcriber)

    def _slow_recording_send(self, chat_id: str, *, prune_during: bool = True):
        """Send a recording whose transcription is slow; a chat list runs while it is being heard."""
        transcriber = Mock()
        heard, go = threading.Event(), threading.Event()

        def transcribe(*args, **kwargs):
            heard.set()
            go.wait(3)
            return "What I said"
        transcriber.transcribe.side_effect = transcribe
        load, provider = self._speech(transcriber)
        result: dict = {}

        def run():
            try:
                with load, provider:
                    result["events"] = list(self.service.send(*self.key[:2], chat_id, "", attachments=[self._recording()]))
            except Exception as error:  # reported by the test
                result["error"] = error

        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(heard.wait(3))
        if prune_during:
            self.service.list_chats(*self.key[:2])  # the page polls the chat list
        go.set()
        thread.join(5)
        return result

    def test_a_chat_is_not_pruned_while_its_recording_is_transcribed(self) -> None:
        chat = self.service.create_chat(*self.key[:2])["id"]
        result = self._slow_recording_send(chat)
        self.assertNotIn("error", result)
        self._finish_workers()
        self.assertTrue(self.source.exists_chat(chat))
        self.assertIn("What I said", str([t["content"] for t in self.source.load(chat) if t["role"] == "user"][-1]))

    def test_send_in_new_chat_holds_the_chat_from_its_creation(self) -> None:
        chat, events = self.service.send_in_new_chat(*self.key[:2], "hello")
        list(events)
        self._finish_workers()
        self.assertTrue(self.source.exists_chat(chat["id"]))
        self.assertEqual(self.service._slot(*self.key[:2]).sending, {})

    def test_send_in_new_chat_tries_again_when_the_new_chat_is_lost(self) -> None:
        real, calls = self.service.send, []

        def flaky(user, agent, chat_id, *args, **kwargs):
            calls.append(chat_id)
            if len(calls) < 3:
                self.source.delete_chat(chat_id)  # pruned before the message was queued
            return real(user, agent, chat_id, *args, **kwargs)

        with patch.object(self.service, "send", side_effect=flaky):
            chat, events = self.service.send_in_new_chat(*self.key[:2], "hello")
        list(events)
        self._finish_workers()
        self.assertEqual(len(set(calls)), 3)
        self.assertEqual(chat["id"], calls[-1])
        self.assertEqual(self.service._slot(*self.key[:2]).sending, {})

    def test_send_in_new_chat_gives_up_with_the_error(self) -> None:
        with patch.object(self.service, "send", side_effect=UnknownChat("unknown chat: {chat_id}", chat_id="x")) as send:
            with self.assertRaises(UnknownChat):
                self.service.send_in_new_chat(*self.key[:2], "hello")
        self.assertEqual(send.call_count, 3)
        self.assertEqual(self.service._slot(*self.key[:2]).sending, {})
