from __future__ import annotations

import unittest

from src.terminal import reviewer
from src.terminal.context import current_run
from tests.chat import test_live_tool_steps as live
from tests.tasks import test_service_steering as steering


class RoundStepsRunTests(steering.SteeringFixture):
    """A real agent run with two tool calls in one round: the second one's review sees the first."""

    use_tools = live.LiveToolStepTests.use_tools

    def test_second_call_review_context_contains_the_first_and_no_duplicate_after_checkpoint(self) -> None:
        seen: dict = {}

        def first(path: str) -> str:
            return "first-result-marker"

        def second(command: str) -> str:
            run = current_run()
            seen["run"] = run
            payload = {"tool": "terminal", "command": command, "round_steps": run.round_steps.snapshot()}
            seen["context"] = reviewer.build_context(payload, [{"role": "user", "content": "go"}], 10_000)
            return "done"

        self.use_tools(
            [{"id": "a", "name": "read", "arguments": {"path": "notes.txt"}}, {"id": "b", "name": "write", "arguments": {"command": "rm x"}}],
            {"read": first, "write": second},
        )
        events = list(self._send("Go"))
        context = seen["context"]
        self.assertIn("- read", context)
        self.assertIn("first-result-marker", context)
        self.assertNotIn("- write ", context.split("Action to review")[0])  # the call being judged is not its own sibling
        # after the round ended and was checkpointed, the saved turn carries the steps: merging adds nothing twice
        agent = self.agents[("user-one", "agent-one")]
        pending = [{"name": a["name"], "arguments": a["arguments"], "result": a["result"]} for a in agent.last_actions]
        merged = reviewer.current_steps([{"role": "user", "content": "go"}, {"role": "assistant", "actions": agent.last_actions, "checkpoint": True}], pending)
        self.assertEqual(len(merged), len(agent.last_actions))


