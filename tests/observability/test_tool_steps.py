"""Tool step recording through the real Agent._iter_tools, with fake handlers and a fake clock."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.agent import agent as agent_module
from src.observability.records import StepKind, StepOutcome
from src.observability.steps import StepRecorder, install_step_recorder, uninstall_step_recorder
from src.providers.cancellation import GenerationCancelled
from src.terminal.context import RunContext, run_context

RUN = "e" * 32
CANARY = "CANARY-5b2f11-do-not-record"


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class ToolStepCase(unittest.TestCase):
    def setUp(self) -> None:
        self.rows: list = []
        self.recorder = StepRecorder(RUN, self.rows.append)
        install_step_recorder(self.recorder)
        self.addCleanup(uninstall_step_recorder, self.recorder)
        self.clock = Clock()
        patcher = patch.object(agent_module, "perf_counter", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        allow = patch.object(agent_module, "tool_allowed", return_value=True)
        allow.start()
        self.addCleanup(allow.stop)

    def agent(self, handlers: dict, mcp: frozenset = frozenset()):
        instance = object.__new__(agent_module.Agent)
        instance.messages, instance.last_actions = [], []
        instance._tool_counter, instance._disposable = 0, False
        instance._tool_handlers = handlers
        instance._mcp_tool_names = mcp
        instance._pending_images, instance.outbox, instance._turn_files = [], [], []
        instance.config = SimpleNamespace(user_id="user-a", level=None, has_memory=False)
        instance._checkpoint = lambda: None
        instance._flush_tool_images = lambda: None
        return instance

    def run_tools(self, instance, name: str, arguments: dict | None = None) -> None:
        instance._run_tools([{"id": "1", "name": name, "arguments": arguments or {}}])

    def pairs(self) -> list[tuple[str, str, str, int]]:
        return [(r.step.value, r.kind, r.outcome.value, r.duration_ms) for r in self.rows]

    def context(self) -> RunContext:
        return RunContext("user-a", "example_agent", "chat-1", broker=None, emit=lambda kind, data: None)


class ToolOutcomeTest(ToolStepCase):
    def test_a_native_tool_is_recorded_with_its_name_and_duration(self) -> None:
        def read(**kwargs) -> str:
            self.clock.now += 0.25
            return "text"

        self.run_tools(self.agent({"read": read}), "read", {"path": f"/x/{CANARY}"})
        self.assertEqual(self.pairs(), [("tool", "read", "ok", 250)])
        self.assertEqual(self.rows[0].user_id, "user-a")

    def test_a_raising_handler_is_an_error_step(self) -> None:
        def bad(**kwargs) -> str:
            self.clock.now += 0.1
            raise RuntimeError(f"boom {CANARY}")

        self.run_tools(self.agent({"read": bad}), "read")
        self.assertEqual(self.pairs(), [("tool", "read", "error", 100)])
        self.assertEqual(self.rows[0].error_type, "RuntimeError")

    def test_a_stopped_tool_is_a_cancelled_step(self) -> None:
        def stopped(**kwargs) -> str:
            self.clock.now += 0.05
            raise GenerationCancelled()

        with self.assertRaises(GenerationCancelled):
            self.run_tools(self.agent({"read": stopped}), "read")
        self.assertEqual(self.pairs(), [("tool", "read", "cancelled", 50)])

    def test_a_handler_that_returns_an_error_text_is_an_error_step(self) -> None:
        self.run_tools(self.agent({"read": lambda **kw: f"error: cannot open {CANARY}"}), "read")
        self.assertEqual([(r.outcome, r.error_type) for r in self.rows], [(StepOutcome.ERROR, "ToolErrorResult")])
        self.assertNotIn(CANARY, repr(self.rows))

    def test_the_word_error_elsewhere_in_a_result_is_ok(self) -> None:
        for text in ("found 3 lines with error: in the log", "Error handling notes", "", '{"content": "error: x"}'):
            with self.subTest(text=text):
                self.rows.clear()
                self.run_tools(self.agent({"read": lambda **kw: text}), "read")
                self.assertEqual([r.outcome for r in self.rows], [StepOutcome.OK])

    def test_a_non_text_result_is_ok(self) -> None:
        self.run_tools(self.agent({"read": lambda **kw: [{"type": "text", "text": "error: x"}]}), "read")
        self.assertEqual([r.outcome for r in self.rows], [StepOutcome.OK])

    def test_every_mcp_tool_is_recorded_as_mcp_whatever_its_name(self) -> None:
        name = f"server-{CANARY}__lookup"
        self.run_tools(self.agent({name: lambda **kw: "ok"}, frozenset({name})), name, {"q": CANARY})
        self.assertEqual([(r.step, r.kind) for r in self.rows], [(StepKind.TOOL, "mcp")])
        self.assertNotIn(CANARY, repr(self.rows))

    def test_calls_refused_before_the_handler_are_not_recorded(self) -> None:
        self.run_tools(self.agent({}), "read")  # unknown tool
        with patch.object(agent_module, "tool_allowed", return_value=False), \
                patch.object(agent_module, "level_refusal", return_value="error: level"):
            self.run_tools(self.agent({"read": lambda **kw: "x"}), "read")  # level refusal
        self.assertEqual(self.rows, [])

    def test_a_name_outside_the_registry_is_not_recorded(self) -> None:
        self.run_tools(self.agent({"custom_thing": lambda **kw: "x"}), "custom_thing")
        self.assertEqual(self.rows, [])

    def test_no_recorder_means_nothing_is_recorded_and_the_tool_still_runs(self) -> None:
        uninstall_step_recorder(self.recorder)
        instance = self.agent({"read": lambda **kw: "fine"})
        self.run_tools(instance, "read")
        self.assertEqual(instance.messages[0]["content"], "fine")
        self.assertEqual(self.rows, [])

    def test_a_failing_sink_never_breaks_the_tool(self) -> None:
        def broken(record) -> None:
            raise OSError("disk")

        uninstall_step_recorder(self.recorder)
        recorder = StepRecorder(RUN, broken)
        install_step_recorder(recorder)
        self.addCleanup(uninstall_step_recorder, recorder)
        instance = self.agent({"read": lambda **kw: "fine"})
        self.run_tools(instance, "read")
        self.assertEqual(instance.messages[0]["content"], "fine")
        self.assertEqual(recorder.sink_errors, {"OSError": 1})


class ApprovalWaitExclusionTest(ToolStepCase):
    def test_the_approval_wait_is_not_part_of_the_tool_time(self) -> None:
        run = self.context()

        def terminal(**kwargs) -> str:
            self.clock.now += 0.2  # the command itself
            self.clock.now += 30.0  # waiting for a person
            run.approval_wait_s += 30.0
            return "done"

        with run_context(run):
            self.run_tools(self.agent({"terminal": terminal}), "terminal", {"command": CANARY})
        self.assertEqual(self.pairs(), [("tool", "terminal", "ok", 200)])

    def test_the_accumulator_is_reset_for_each_call(self) -> None:
        run = self.context()
        run.approval_wait_s = 99.0  # left over from an earlier call

        def quick(**kwargs) -> str:
            self.clock.now += 0.1
            return "x"

        with run_context(run):
            self.run_tools(self.agent({"read": quick}), "read")
        self.assertEqual(self.pairs(), [("tool", "read", "ok", 100)])

    def test_a_wait_longer_than_the_wall_time_is_clamped_to_zero(self) -> None:
        run = self.context()

        def odd(**kwargs) -> str:
            run.approval_wait_s += 5.0
            return "x"

        with run_context(run):
            self.run_tools(self.agent({"read": odd}), "read")
        self.assertEqual(self.pairs(), [("tool", "read", "ok", 0)])


if __name__ == "__main__":
    unittest.main()
