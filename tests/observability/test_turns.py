"""Turn records: the single service choke point (web, telegram and system channels), outcomes and the off switch."""
from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace

from src.observability.records import TurnChannel, TurnOutcome, TurnRecord
from src.observability.turns import TurnRecorder, install_turn_recorder, record_turn, uninstall_turn_recorder
from src.service.dream import DreamManager
from tests.tasks.test_service_steering import SteeringFixture

RUN = "e" * 32


class RecordTests(unittest.TestCase):
    def test_validation(self) -> None:
        TurnRecord(RUN, 1.0, "user-a", TurnChannel.WEB, TurnOutcome.OK, 5)
        for kwargs in ({"user_id": "bad id"}, {"duration_ms": -1}, {"duration_ms": None}, {"channel": "web"}, {"run_id": "x"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                TurnRecord(**{"run_id": RUN, "at": 1.0, "user_id": "user-a", "channel": TurnChannel.WEB,
                              "outcome": TurnOutcome.OK, "duration_ms": 5, **kwargs})

    def test_recorder_never_raises(self) -> None:
        def boom(_):
            raise RuntimeError("down")

        recorder = TurnRecorder(RUN, boom)
        self.assertFalse(recorder.record("user-a", TurnChannel.WEB, TurnOutcome.OK, 3))
        self.assertFalse(recorder.record("bad id", TurnChannel.WEB, TurnOutcome.OK, 3))
        self.assertEqual((recorder.sink_errors, recorder.rejected), (1, 1))

    def test_off_records_nothing(self) -> None:
        record_turn("user-a", TurnChannel.WEB, TurnOutcome.OK, 1)  # no recorder installed: a no-op


class ServiceTurnTests(SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        self.rows: list[TurnRecord] = []
        self.recorder = TurnRecorder(RUN, self.rows.append)
        install_turn_recorder(self.recorder)
        self.addCleanup(uninstall_turn_recorder, self.recorder)

    def send(self, text: str, channel: str | None):
        return list(self.service.send("user-one", "agent-one", self.chat, text, stream=True, channel=channel))

    def pairs(self) -> list[tuple[str, str]]:
        return [(r.channel.value, r.outcome.value) for r in self.rows]

    def test_web_and_telegram_turns_are_recorded_once_each(self) -> None:
        self.send("hello web", "web")
        self.send("hello telegram", "telegram")
        self.service.send("user-one", "agent-one", self.chat, "no channel", stream=False)
        self._finish_workers()
        self.assertEqual(self.pairs(), [("web", "ok"), ("telegram", "ok"), ("other", "ok")])
        self.assertTrue(all(r.user_id == "user-one" and r.duration_ms >= 0 for r in self.rows))
        self.assertNotIn("hello", repr(self.rows))

    def test_failed_turn_is_an_error(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "provider unavailable"):
            self.send("fail", "web")
        self.assertEqual(self.pairs(), [("web", "error")])
        (card,) = self.sources["user-one", "agent-one"].undismissed_errors(self.chat)
        self.assertEqual(card["error"], {"code": None, "message": "provider unavailable"})

    def test_retry_attempts_each_record_their_own_outcome(self) -> None:
        from src.providers.chatgpt_subscription.errors import UsageLimitReached

        provider = self.providers["user-one", "agent-one"]
        normal = provider.invoke.side_effect
        provider.invoke.side_effect = UsageLimitReached("temporary limit")
        with self.assertRaises(UsageLimitReached):
            self.send("example", "web")
        source = self.sources["user-one", "agent-one"]
        (card,) = source.undismissed_errors(self.chat)
        retry = ("user-one", "agent-one", self.chat, card["error_id"])
        with self.assertRaises(UsageLimitReached):
            list(self.service.retry_reply(*retry, requester="user-one"))
        (replacement,) = source.undismissed_errors(self.chat)
        provider.invoke.side_effect = normal
        list(self.service.retry_reply(*retry[:3], replacement["error_id"], requester="user-one"))
        self.assertEqual(self.pairs(), [("web", "error"), ("web", "error"), ("web", "ok")])
        self.assertEqual(source.undismissed_errors(self.chat), [])

    def test_replaced_turn_is_interrupted(self) -> None:
        started, release = self._gate("Original")
        old = self.service.send("user-one", "agent-one", self.chat, "Original", stream=True, channel="web")
        self.assertTrue(started.wait(2))
        new = self.service.send("user-one", "agent-one", self.chat, "Correction", stream=True, channel="web")
        release.set()
        list(old), list(new)
        self.assertEqual(self.pairs(), [("web", "interrupted"), ("web", "ok")])

    def test_task_and_automation_chats_are_labelled(self) -> None:
        from src.core.sources.conversations import ChatTask

        conversations = self.sources[("user-one", "agent-one")]
        run = SimpleNamespace(channel=None, chat_id=self.chat, source=None)
        for automation, label in ((False, "task"), (True, "automation")):
            mark = ChatTask(task_id="t1", parent_agent_id="agent-two", parent_chat_id="c", automation=automation)
            conversations._task_path(self.chat).write_text(mark.model_dump_json(), encoding="utf-8")
            self.assertEqual(self.service._turn_channel("user-one", "agent-one", run).value, label)
        conversations.clear_task_mark(self.chat)
        self.assertEqual(self.service._turn_channel("user-one", "agent-one", run).value, "other")
        wake = SimpleNamespace(channel=None, chat_id=self.chat, source="task")
        self.assertEqual(self.service._turn_channel("user-one", "agent-one", wake).value, "task")

    def test_off_service_records_nothing(self) -> None:
        uninstall_turn_recorder(self.recorder)
        self.send("hello", "web")
        self.assertEqual(self.rows, [])


class DreamTurnTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rows: list[TurnRecord] = []
        recorder = TurnRecorder(RUN, self.rows.append)
        install_turn_recorder(recorder)
        self.addCleanup(uninstall_turn_recorder, recorder)

    def run_dream(self, status: str | None) -> None:
        manager = DreamManager.__new__(DreamManager)
        manager._guard = threading.Lock()
        manager._running = {}
        manager._deps = SimpleNamespace(clock=lambda: __import__("datetime").datetime.now())
        sources = SimpleNamespace(dream_state=lambda: SimpleNamespace(update_state=lambda fn: None))
        runner = SimpleNamespace(run=lambda: {"status": status}, sources=sources)
        lock = threading.Lock()
        lock.acquire()
        config = SimpleNamespace(user_id="user-a", dream=SimpleNamespace(notify_telegram=False))
        manager._run(("user-a", "nova"), config, runner, lock)

    def test_dream_outcomes(self) -> None:
        for status in ("completed", "cancelled", "timed_out", "failed"):
            self.run_dream(status)
        self.assertEqual(
            [(r.channel.value, r.outcome.value) for r in self.rows],
            [("dream", "ok"), ("dream", "cancelled"), ("dream", "interrupted"), ("dream", "error")],
        )


if __name__ == "__main__":
    unittest.main()
