"""Approval step recording: cards, every outcome, the smart reviewer, rule allows, wait accumulation, privacy."""
from __future__ import annotations

import threading
import time
import unittest

from src.observability.records import StepKind
from src.observability.steps import StepRecorder, install_step_recorder, uninstall_step_recorder
from src.terminal.approvals import ApprovalBroker
from src.terminal.context import run_context
from tests.approvals.test_approval_modes import ModeCase, reviewer
from tests.support.terminal_helpers import Responder

RUN = "d" * 32
CANARY = "CANARY-5b3c22-do-not-record"


class StepCase(unittest.TestCase):
    def setUp(self) -> None:
        self.rows: list = []
        recorder = StepRecorder(RUN, self.rows.append)
        install_step_recorder(recorder)
        self.addCleanup(uninstall_step_recorder, recorder)

    def pairs(self) -> list[tuple[str, str, str]]:
        return [(r.step.value, r.kind, r.outcome.value) for r in self.rows]


class BrokerStepTests(StepCase):
    def setUp(self) -> None:
        super().setUp()
        self.broker = ApprovalBroker(5)
        self.addCleanup(self.broker.close)

    def ask(self, responder: Responder, *, kind: str | None = "local", timeout: float = 5.0, run=None):
        extra = {} if kind is None else {"backend_kind": kind}
        return self.broker.request("u", "a", "chat1", run or responder, "terminal", f"echo {CANARY}", f"/w/{CANARY}",
                                   "why", "manual", backend=f"name-{CANARY}", timeout_seconds=timeout, **extra)

    def test_a_user_approval_is_recorded_with_the_backend_kind_only(self) -> None:
        self.assertTrue(self.ask(Responder(self.broker, "approve"), kind="sandbox").approved)
        self.assertEqual(self.pairs(), [("approval", "sandbox", "user_approved")])
        self.assertEqual(self.rows[0].user_id, "u")
        self.assertNotIn(CANARY, repr(self.rows))

    def test_a_denial(self) -> None:
        self.ask(Responder(self.broker, "deny"), kind="machine")
        self.assertEqual(self.pairs(), [("approval", "machine", "denied")])

    def test_a_card_that_is_not_a_terminal_action_is_internal(self) -> None:
        self.ask(Responder(self.broker, "approve"), kind=None)
        self.assertEqual(self.pairs(), [("approval", "internal", "user_approved")])

    def test_a_timeout(self) -> None:
        self.ask(Responder(self.broker, None), timeout=0.3)
        self.assertEqual(self.pairs(), [("approval", "local", "timed_out")])
        self.assertGreaterEqual(self.rows[0].duration_ms, 250)

    def test_a_cancelled_run(self) -> None:
        responder = Responder(self.broker, None)
        threading.Timer(0.3, responder.cancellation.cancel).start()
        self.ask(responder)
        self.assertEqual(self.pairs(), [("approval", "local", "cancelled")])

    def test_a_service_shutdown(self) -> None:
        responder = Responder(self.broker, None)
        threading.Timer(0.3, self.broker.close).start()
        self.ask(responder)
        self.assertEqual(self.pairs(), [("approval", "local", "shutdown")])

    def test_a_refusal_without_a_card_is_not_recorded(self) -> None:
        responder = Responder(self.broker, "approve")
        responder.approval_gate = lambda: "task approval cap reached"
        self.assertFalse(self.ask(responder, run=responder).approved)
        self.broker.close()
        self.ask(Responder(self.broker, "approve"))  # after shutdown: nobody is asked
        self.assertEqual(self.rows, [])

    def test_the_wait_is_added_to_the_runs_accumulator(self) -> None:
        context = Responder(self.broker, None).context()
        threading.Timer(0.3, lambda: self.broker.resolve(self.broker.pending("u", "a", "chat1")[0]["id"], "u", "approve")).start()
        self.ask(Responder(self.broker, None), run=context)
        self.assertGreaterEqual(context.approval_wait_s, 0.25)
        self.assertAlmostEqual(context.approval_wait_s * 1000, self.rows[0].duration_ms, delta=50)

    def test_a_run_without_the_accumulator_still_works(self) -> None:
        self.assertTrue(self.ask(Responder(self.broker, "approve")).approved)  # the test responder has no approval_wait_s
        self.assertEqual(len(self.rows), 1)


class SessionStepTests(StepCase, ModeCase):
    def setUp(self) -> None:
        StepCase.setUp(self)
        ModeCase.setUp(self)

    def test_the_card_of_a_terminal_command_carries_the_backend_kind_not_its_name(self) -> None:
        self.go("echo asked", "normal")
        self.assertEqual(len(self.rows), 1)
        self.assertIn(self.rows[0].kind, {"local", "sandbox", "machine"})
        self.assertNotIn("box", repr(self.rows))

    def test_a_rule_allow_is_not_recorded(self) -> None:
        _, _, _, decision = self.go("echo allowed", "normal")
        self.assertEqual((decision, self.rows), ("auto:rule", []))

    def test_unrestricted_auto_allow_is_not_recorded(self) -> None:
        self.go("echo asked", "unrestricted")
        self.assertEqual(self.rows, [])

    def test_a_reviewer_approval(self) -> None:
        _, _, _, decision = self.go("echo asked", "smart", review=reviewer("approve"))
        self.assertEqual((decision, self.pairs()), ("approved:reviewer", [("approval", "reviewer", "approved")]))

    def test_a_reviewer_escalation_then_the_card(self) -> None:
        self.go("echo asked", "smart", review=reviewer("escalate"))
        self.assertEqual(self.pairs(), [("approval", "reviewer", "escalated"), ("approval", "machine", "user_approved")])

    def test_a_reviewer_that_failed_is_an_error(self) -> None:
        def failed(payload: dict):
            from types import SimpleNamespace
            return SimpleNamespace(verdict="escalate", approved=False, explanation="", reason="no key")

        self.go("echo asked", "smart", review=failed)
        self.assertEqual(self.pairs()[0], ("approval", "reviewer", "error"))

    def test_a_reviewer_that_breaks_its_contract_is_an_error(self) -> None:
        def broken(payload: dict):
            raise RuntimeError(CANARY)

        self.go("echo asked", "smart", review=broken)
        self.assertEqual(self.pairs()[0], ("approval", "reviewer", "error"))
        self.assertNotIn(CANARY, repr(self.rows))

    def test_no_reviewer_records_no_reviewer_step(self) -> None:
        self.go("echo asked", "smart", review=None)
        self.assertNotIn("reviewer", [r.kind for r in self.rows])

    def test_the_reviewer_time_counts_as_approval_wait(self) -> None:
        responder = Responder(ApprovalBroker(2), answer="approve")
        context = responder.context()

        def slow(payload: dict):
            from types import SimpleNamespace
            time.sleep(0.2)
            return SimpleNamespace(verdict="approve", approved=True, explanation="", reason="")

        context.approval_mode, context.review = "smart", slow
        with run_context(context):
            self.session().run("terminal", "echo asked", "echo asked")
        self.assertGreaterEqual(context.approval_wait_s, 0.2)
        self.assertEqual([r.step for r in self.rows], [StepKind.APPROVAL])


if __name__ == "__main__":
    unittest.main()
