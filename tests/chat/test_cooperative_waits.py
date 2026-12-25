"""A queued web message ends `task_wait` and `process_wait` early; the reply then reaches its next model call."""
from __future__ import annotations

import threading

from src.terminal.context import current_run
from tests.tasks.test_service_steering import SteeringFixture

KEY = ("user-one", "agent-one")


class WaitingReplyFixture(SteeringFixture):
    """A reply whose first model call asks for a `wait` tool that opts in like `task_wait` and `process_wait`."""

    def setUp(self) -> None:
        super().setUp()
        self.entered = threading.Event()
        self.leave = threading.Event()  # set: the fake wait gives up on its own
        self.waited: list[bool] = []  # per wait call: ended because the predicate said so
        self.opted_in: list[bool] = []
        self.before_wait = lambda: None

    def _factory(self, user, agent, chat_id):
        instance = super()._factory(user, agent, chat_id)
        instance._tool_handlers = {"process_wait": self._wait_tool}
        instance._tool_specs = [{"type": "function", "function": {"name": "process_wait"}}]
        return instance

    def _wait_tool(self, **_) -> str:
        run = current_run()
        predicate = run.input_pending
        self.opted_in.append(predicate is not None)
        self.entered.set()
        for _ in range(200):
            if predicate is not None and predicate():
                self.waited.append(True)
                return "woke early"
            if self.leave.wait(0.02):
                break
        self.waited.append(False)
        return "timed out"

    def script(self, *calls) -> None:
        queue = list(calls)

        def invoke(messages, model, **kwargs):
            self.calls[KEY].append({"context": [dict(m) for m in messages], "cancellation": kwargs.get("cancellation")})
            call = queue.pop(0)
            return call() if callable(call) else (chunk for chunk in call)
        self.providers[KEY].invoke.side_effect = invoke

    def asks_to_wait(self):
        def call():
            self.before_wait()
            yield "content", "waiting"
            yield {"tool_calls": [{"id": "w1", "name": "process_wait", "arguments": {}}]}
        return call

    def say(self, text: str):
        return [("content", text)]

    def start(self, channel: str = "web", chat: str | None = None):
        return self.service.send(*KEY, chat or self.chat, "Go", stream=True, channel=channel)


class QueuedInputEndsTheWaitTests(WaitingReplyFixture):
    def test_a_message_queued_during_the_wait_reaches_the_next_model_call(self) -> None:
        self.script(self.asks_to_wait(), self.say("Seen"))
        events = self.start()
        self.assertTrue(self.entered.wait(3))
        self.service.queue_add(*KEY, self.chat, "Second", author="user-one")
        kinds = [event.kind for event in events]
        self._finish_workers()
        self.assertEqual((self.opted_in, self.waited), ([True], [True]))
        self.assertNotIn("interrupted", kinds)
        self.assertEqual(kinds.count("queue_injected"), 1)
        context = self.calls[KEY][1]["context"]
        self.assertEqual([m["role"] for m in context[-3:]], ["assistant", "tool", "user"])
        self.assertEqual(context[-2]["content"], "woke early")
        self.assertTrue(context[-1]["content"].endswith("Second"))
        turns = self.sources[KEY].load(self.chat)
        self.assertEqual([t["role"] for t in turns], ["user", "assistant", "user", "assistant"])
        self.assertEqual(turns[1]["actions"][0]["result"], "woke early")
        self.assertEqual(turns[2]["content"], "Second")
        self.assertFalse(self.sources[KEY].has_queue(self.chat))
        self.assertFalse(self.calls[KEY][0]["cancellation"].is_cancelled())

    def test_a_message_already_pending_ends_the_wait_at_once(self) -> None:
        self.before_wait = lambda: self.service.queue_add(*KEY, self.chat, "Earlier")
        self.script(self.asks_to_wait(), self.say("Seen"))
        events = self.start()
        kinds = [event.kind for event in events]
        self._finish_workers()
        self.assertEqual(self.waited, [True])
        self.assertEqual(kinds.count("queue_injected"), 1)
        self.assertTrue(self.calls[KEY][1]["context"][-1]["content"].endswith("Earlier"))

    def test_a_held_queue_does_not_end_the_wait(self) -> None:
        self.script(self.asks_to_wait(), self.say("Done"), self.say("Late"))
        events = self.start()
        self.assertTrue(self.entered.wait(3))
        self.service.queue_add(*KEY, self.chat, "Edited")
        self.service.queue_hold(*KEY, self.chat, True)
        self.leave.set()
        kinds = [event.kind for event in events]
        self.assertEqual(self.waited, [False])
        self.assertNotIn("queue_injected", kinds)
        self.assertTrue(self.sources[KEY].has_queue(self.chat))
        self.service.queue_hold(*KEY, self.chat, False)
        self._finish_workers()

    def test_a_stopped_reply_is_not_told_to_yield(self) -> None:
        self.script(self.asks_to_wait())
        events = self.start()
        self.assertTrue(self.entered.wait(3))
        self.service.queue_add(*KEY, self.chat, "Second")
        self.calls[KEY][0]["cancellation"].cancel("stopped")
        self.leave.set()
        list(events)
        self._finish_workers()
        self.assertEqual(self.waited[:1], [False])

    def test_a_message_queued_in_another_chat_is_not_seen(self) -> None:
        self.sources[KEY].append(self.chat, "user", "kept")  # creating a chat prunes the empty ones
        other = self.service.create_chat(*KEY)["id"]
        self.sources[KEY].append(other, "user", "kept")
        self.sources[KEY].queue_add(other, "Elsewhere", [])
        self.script(self.asks_to_wait(), self.say("Done"))
        events = self.start()
        self.assertTrue(self.entered.wait(3))
        self.leave.set()
        list(events)
        self._finish_workers()
        self.assertEqual(self.waited, [False])

    def test_a_telegram_reply_does_not_opt_in(self) -> None:
        self.script(self.asks_to_wait(), self.say("Done"))
        events = self.start(channel="telegram")
        self.assertTrue(self.entered.wait(3))
        self.leave.set()
        list(events)
        self._finish_workers()
        self.assertEqual(self.opted_in, [False])
