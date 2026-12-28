"""Terminal log lines are fixed events with numbers only: no command, reason, path or error text."""
from __future__ import annotations

import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from src.terminal import reviewer
from src.terminal.audit import audit_writable
from src.terminal.backends import Result
from src.terminal.context import RunContext, run_context
from src.terminal.protected import build_protected
from tests.support.log_capture import JsonCapture
from tests.support.terminal_helpers import FakeBackend, make_session

CANARIES = ("CANARY-CMD", "CANARY-REASON", "CANARY-PATH", "CANARY-ERROR", "CANARY-OUT")
CMD = "echo CANARY-CMD"


class SessionLogTests(unittest.TestCase):
    def session(self, handler=None, approvals="off", **kwargs):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        audit = Path(directory.name) / "audit.jsonl"
        return make_session(FakeBackend(handler), approvals, audit_file=audit, **kwargs), audit

    def test_finished_command_logs_a_fixed_event_with_duration_and_user(self) -> None:
        session, _ = self.session(lambda *a: Result(0, "CANARY-OUT\n"))
        with JsonCapture() as cap:
            session.run("terminal", CMD, CMD)
        records = cap.assert_fixed(self, "terminal", CANARIES)
        done = [r for r in records if r["event"] == "terminal.command.succeeded"]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["user_id"], "u")
        self.assertIsInstance(done[0]["duration_ms"], int)
        self.assertEqual(set(done[0]) - {"ts", "level", "run", "component", "event"}, {"user_id", "duration_ms"})

    def test_failed_and_timed_out_commands_have_their_own_events(self) -> None:
        for result, event in ((Result(3, "CANARY-OUT"), "terminal.command.failed"),
                              (Result(124, "CANARY-OUT", timed_out=True), "terminal.command.timed_out")):
            session, _ = self.session(lambda *a, r=result: r)
            with self.subTest(event=event), JsonCapture() as cap:
                session.run("terminal", CMD, CMD)
                self.assertIn(event, cap.events("terminal"))
                cap.assert_fixed(self, "terminal", CANARIES)

    def test_a_denied_command_logs_no_command_and_no_reason(self) -> None:
        session, _ = self.session()
        with JsonCapture() as cap:
            result, denial = session.run("terminal", CMD, "rm -rf " + "/ CANARY-CMD")
        self.assertIsNone(result)
        self.assertIn("terminal.command.not_run", cap.events("terminal"))
        cap.assert_fixed(self, "terminal", CANARIES)

    def test_unwritable_audit_logs_a_fixed_error_and_still_refuses(self) -> None:
        with TemporaryDirectory() as directory:
            blocker = Path(directory) / "CANARY-PATH"
            blocker.write_text("x")
            session = make_session(FakeBackend(), "off", audit_file=blocker / "a.jsonl")
            with JsonCapture() as cap:
                result, denial = session.run("terminal", CMD, CMD)
        self.assertIsNone(result)
        self.assertTrue(denial)  # the model still gets the refusal text
        self.assertIn("terminal.audit.unwritable", cap.events("terminal"))
        cap.assert_fixed(self, "terminal", CANARIES)

    def test_refusal_before_run_logs_no_reason_or_command(self) -> None:
        session, audit = self.session()
        with JsonCapture() as cap:
            session.audit_refusal("terminal", CMD, "CANARY-REASON")
        self.assertIn("terminal.command.refused", cap.events("terminal"))
        cap.assert_fixed(self, "terminal", CANARIES)
        self.assertIn("denied:invalid", audit.read_text())  # the audit record is a separate, intentional stream

    def test_audit_file_still_records_the_command(self) -> None:
        session, audit = self.session()
        session.run("terminal", CMD, CMD)
        self.assertIn("CANARY-CMD", audit.read_text())

    def test_review_verdict_logs_the_verdict_not_the_explanation(self) -> None:
        for verdict, event in (("approve", "terminal.review.approve"), ("escalate", "terminal.review.escalate"),
                               ("weird", "terminal.review.unknown")):
            run = SimpleNamespace(review=lambda payload, v=verdict: reviewer.ReviewResult(v, "CANARY-REASON", True, 2),
                                  cancellation=None)
            with self.subTest(verdict=verdict), JsonCapture() as cap:
                make_session().__class__._review(run, {})
                records = cap.assert_fixed(self, "terminal", CANARIES)
                self.assertEqual([r["event"] for r in records], [event])
                self.assertEqual(records[0]["attempt"], 2)

    def test_a_broken_reviewer_logs_type_and_frames_only(self) -> None:
        def boom(payload):
            raise RuntimeError("CANARY-ERROR")
        run = SimpleNamespace(review=boom, cancellation=None)
        with JsonCapture() as cap:
            self.assertIsNone(make_session().__class__._review(run, {}))
        records = cap.assert_fixed(self, "terminal", CANARIES)
        self.assertEqual(records[0]["event"], "terminal.review.broken")
        self.assertEqual(records[0]["exc"]["type"], "RuntimeError")


class ReviewerLogTests(unittest.TestCase):
    def test_provider_failure_text_is_not_logged(self) -> None:
        def ask(messages):
            raise RuntimeError("CANARY-ERROR")
        with JsonCapture() as cap:
            result = reviewer.review({"command": "CANARY-CMD"}, [], ask)
        self.assertEqual(result.verdict, "escalate")  # the caller still gets the failure reason
        records = cap.assert_fixed(self, "terminal", CANARIES)
        self.assertEqual(records[0]["event"], "terminal.review.call_failed")
        self.assertEqual(records[0]["error_type"], "RuntimeError")

class AuditAndProtectedLogTests(unittest.TestCase):
    def test_audit_path_is_not_logged(self) -> None:
        with TemporaryDirectory() as directory:
            blocker = Path(directory) / "CANARY-PATH"
            blocker.write_text("x")
            with JsonCapture() as cap:
                self.assertFalse(audit_writable(blocker / "a.jsonl"))
        records = cap.assert_fixed(self, "terminal", CANARIES)
        self.assertEqual(records[0]["event"], "terminal.audit.unwritable")


    def test_unparsable_user_yaml_logs_a_fixed_event_without_the_path(self) -> None:
        with TemporaryDirectory() as directory:
            user = Path(directory) / "user-a"
            user.mkdir()
            (user / "user.yaml").write_text("key_file: CANARY-PATH\n  : [broken")
            with JsonCapture() as cap:
                build_protected(config_dir=directory, repo_root=directory, app_root=None)
        records = cap.assert_fixed(self, "terminal", CANARIES)
        self.assertIn("terminal.protected.config_unparsed", [r["event"] for r in records])


if __name__ == "__main__":
    unittest.main()
