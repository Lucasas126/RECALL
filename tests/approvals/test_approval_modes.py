"""Approval modes (manual, normal, smart, unrestricted) in the terminal session: the policy matrix and its audit."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from src.config.models import AgentTerminalBackend, AgentTerminalConfig, TerminalSettings
from src.terminal.approvals import ApprovalBroker
from src.terminal.context import run_context
from src.terminal.rules import ApprovalRuleList, RuleSet
from src.terminal.session import TerminalSession
from tests.support.terminal_helpers import FakeBackend, Responder

HARDLINE = "rm -rf " + "/"
DANGEROUS = "rm -rf build"
RULES = RuleSet.build(ApprovalRuleList.model_validate({"rules": [
    {"verdict": "allow", "tool": "terminal", "command": "echo allowed"},
    {"verdict": "ask", "tool": "terminal", "command": "echo asked"},
    {"verdict": "deny", "tool": "terminal", "command": "echo denied", "reason": "no way"},
]}), None, None)


def reviewer(verdict: str, explanation: str = "fits the request"):
    calls: list[dict] = []

    def review(payload: dict):
        calls.append(payload)
        return SimpleNamespace(verdict=verdict, approved=verdict == "approve", explanation=explanation, reason="")

    review.calls = calls  # type: ignore[attr-defined]
    return review


class ModeCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.audit = Path(directory.name) / "audit.jsonl"
        self.backend = FakeBackend()

    def session(self, shorthand: str | None = None, rules: RuleSet | None = RULES) -> TerminalSession:
        entry = AgentTerminalBackend(workdir="~/workspace", **({"approvals": shorthand} if shorthand else {}))
        return TerminalSession(
            self.backend, AgentTerminalConfig(backends={"box": entry}), TerminalSettings(),
            user_id="u", agent_id="a", name="box", audit_file=self.audit, rules=rules,
        )

    def go(self, command: str, mode: str, *, answer: str | None = "approve", attended: bool = True, review=None,
           shorthand: str | None = None, rules: RuleSet | None = RULES):
        """Run `command` in `mode`; returns (result or None, denial text, the responder, the audit decision)."""
        responder = Responder(ApprovalBroker(2), answer=answer)
        context = responder.context(interactive=attended)
        context.approval_mode, context.review = mode, review
        with run_context(context):
            result, denial = self.session(shorthand, rules).run("terminal", command, command)
        records = [json.loads(line) for line in self.audit.read_text(encoding="utf-8").splitlines()]
        return result, denial, responder, records[-1]["decision"]

    @staticmethod
    def cards(responder: Responder) -> list[dict]:
        return [data for kind, data in responder.events if kind == "approval"]


class ManualTests(ModeCase):
    def test_a_rule_allow_becomes_a_card(self) -> None:
        result, _, responder, decision = self.go("echo allowed", "manual")
        self.assertIsNotNone(result)
        self.assertEqual(len(self.cards(responder)), 1)
        self.assertEqual(decision, "approved")

    def test_the_shorthand_off_becomes_a_card(self) -> None:
        _, _, responder, _ = self.go("ls", "manual", shorthand="off")
        self.assertEqual(len(self.cards(responder)), 1)

    def test_a_denied_card_does_not_run(self) -> None:
        result, denial, _, decision = self.go("echo allowed", "manual", answer="deny")
        self.assertIsNone(result)
        self.assertIn("did not approve", denial)
        self.assertEqual(decision, "denied:denied by user")

    def test_a_deny_rule_still_denies(self) -> None:
        result, denial, responder, decision = self.go("echo denied", "manual")
        self.assertIsNone(result)
        self.assertEqual((decision, self.cards(responder)), ("denied:rule", []))
        self.assertIn("no way", denial)

    def test_unattended_is_denied(self) -> None:
        result, _, responder, decision = self.go("echo allowed", "manual", attended=False)
        self.assertIsNone(result)
        self.assertEqual((decision, self.cards(responder)), ("denied:unattended", []))

    def test_the_card_does_not_offer_to_remember_an_allow(self) -> None:
        _, _, responder, _ = self.go("echo allowed", "manual")
        self.assertNotIn("agent", self.cards(responder)[0]["options"])


class NormalTests(ModeCase):
    def test_the_verdicts_are_the_rules(self) -> None:
        result, _, responder, decision = self.go("echo allowed", "normal")
        self.assertEqual((decision, self.cards(responder)), ("auto:rule", []))
        _, _, responder, decision = self.go("echo asked", "normal")
        self.assertEqual((decision, len(self.cards(responder))), ("approved", 1))
        result, _, responder, decision = self.go("echo denied", "normal")
        self.assertEqual((result, decision), (None, "denied:rule"))

    def test_the_reviewer_is_never_called(self) -> None:
        review = reviewer("approve")
        self.go("echo asked", "normal", review=review)
        self.assertEqual(review.calls, [])


class SmartTests(ModeCase):
    def test_approve_runs_without_a_card(self) -> None:
        review = reviewer("approve", "it lists a folder")
        result, _, responder, decision = self.go("echo asked", "smart", review=review)
        self.assertIsNotNone(result)
        self.assertEqual((decision, self.cards(responder)), ("approved:reviewer", []))
        self.assertEqual(result.approval, "[approved by the reviewer]")
        self.assertEqual(json.loads(self.audit.read_text().splitlines()[-1])["explanation"], "it lists a folder")
        payload = review.calls[0]
        self.assertEqual((payload["tool"], payload["command"], payload["backend"], payload["chat_id"]), ("terminal", "echo asked", "box", "chat1"))

    def test_escalate_shows_the_card_with_the_explanation_and_no_second_explainer(self) -> None:
        review = reviewer("escalate", "deletes files the user did not mention")
        explained: list[dict] = []
        responder = Responder(ApprovalBroker(2), answer="approve")
        context = responder.context()
        context.approval_mode, context.review, context.explain = "smart", review, lambda payload: explained.append(payload)
        with run_context(context):
            result, _ = self.session().run("terminal", DANGEROUS, DANGEROUS)
        card = self.cards(responder)[0]
        self.assertEqual(card["explanation"], "deletes files the user did not mention")
        self.assertEqual(card["risk"], "dangerous")
        self.assertEqual(explained, [])
        self.assertIsNotNone(result)

    def test_dangerous_actions_are_reviewed_too(self) -> None:
        review = reviewer("approve")
        result, _, _, decision = self.go(DANGEROUS, "smart", review=review)
        self.assertEqual((decision, len(review.calls)), ("approved:reviewer", 1))

    def test_allow_verdicts_are_not_reviewed(self) -> None:
        review = reviewer("approve")
        _, _, _, decision = self.go("echo allowed", "smart", review=review)
        self.assertEqual((decision, review.calls), ("auto:rule", []))

    def test_session_grants_are_not_reviewed(self) -> None:
        review = reviewer("escalate")
        broker = ApprovalBroker(2)
        responder = Responder(broker, answer=None)
        responder.emit = lambda kind, data: (  # type: ignore[method-assign]
            kind == "approval" and broker.resolve(data["id"], "u", "approve", "session")
        )
        context = responder.context()
        context.approval_mode, context.review = "smart", review
        with run_context(context):
            session = self.session()
            session.run("terminal", "echo asked", "echo asked")
            self.assertEqual(len(review.calls), 1)
            session.run("terminal", "echo asked", "echo asked")
        self.assertEqual(len(review.calls), 1)

    def test_a_deny_rule_is_not_reviewed(self) -> None:
        review = reviewer("approve")
        result, _, _, decision = self.go("echo denied", "smart", review=review)
        self.assertEqual((result, decision, review.calls), (None, "denied:rule", []))

    def test_no_reviewer_escalates(self) -> None:
        _, _, responder, decision = self.go("echo asked", "smart", review=None)
        self.assertEqual((decision, len(self.cards(responder))), ("approved", 1))

    def test_a_failed_review_flags_the_card_apart_from_the_explanation(self) -> None:
        def failed(payload):
            return SimpleNamespace(verdict="escalate", approved=False, explanation="", reason="timed out after 20s")

        _, _, responder, decision = self.go("echo asked", "smart", review=failed)
        card = self.cards(responder)[0]
        self.assertEqual(decision, "approved")
        self.assertEqual((card["review_failed"], card["review_reason"]), (True, "timed out after 20s"))
        self.assertNotIn("explanation", card)
        self.assertEqual(json.loads(self.audit.read_text().splitlines()[-1])["review_failed"], "timed out after 20s")

    def test_a_real_explanation_is_not_a_failure(self) -> None:
        review = reviewer("escalate", "not what you asked")
        _, _, responder, _ = self.go("echo asked", "smart", review=review)
        card = self.cards(responder)[0]
        self.assertEqual(card["explanation"], "not what you asked")
        self.assertNotIn("review_failed", card)

    def test_a_reviewer_that_raises_escalates(self) -> None:
        def broken(payload):
            raise RuntimeError("boom")

        _, _, responder, decision = self.go("echo asked", "smart", review=broken)
        self.assertEqual((decision, len(self.cards(responder))), ("approved", 1))

    def test_unattended_approve_runs_and_escalate_is_denied(self) -> None:
        result, _, _, decision = self.go("echo asked", "smart", attended=False, review=reviewer("approve"))
        self.assertEqual((result is not None, decision), (True, "approved:reviewer"))
        result, denial, responder, decision = self.go("echo asked", "smart", attended=False, review=reviewer("escalate"))
        self.assertEqual((result, decision, self.cards(responder)), (None, "denied:unattended", []))
        self.assertIn("nobody is attached", denial)

    def test_unattended_shorthand_manual_is_reviewed(self) -> None:
        result, _, _, decision = self.go("ls", "smart", attended=False, shorthand="manual", review=reviewer("approve"))
        self.assertEqual((result is not None, decision), (True, "approved:reviewer"))


class UnrestrictedTests(ModeCase):
    def test_ask_and_dangerous_run_without_a_card(self) -> None:
        for command in ("echo asked", DANGEROUS):
            result, _, responder, decision = self.go(command, "unrestricted")
            self.assertIsNotNone(result)
            self.assertEqual((decision, self.cards(responder)), ("auto:unrestricted", []))
            self.assertEqual(result.approval, "[ran without approval: unrestricted mode]")

    def test_unattended_ask_runs(self) -> None:
        result, _, _, decision = self.go("echo asked", "unrestricted", attended=False)
        self.assertEqual((result is not None, decision), (True, "auto:unrestricted"))

    def test_a_deny_rule_shows_a_flagged_card(self) -> None:
        result, _, responder, decision = self.go("echo denied", "unrestricted")
        card = self.cards(responder)[0]
        self.assertTrue(card["denied_by_rule"])
        self.assertIn("explicitly denied by", card["reason"])
        self.assertIn("this chat is unrestricted", card["reason"])
        self.assertEqual(card["options"], ["once"])
        self.assertEqual((result is not None, decision), (True, "approved:unrestricted-deny-card"))
        self.assertEqual(result.approval, "[approved by the user although a rule denied it]")

    def test_a_refused_deny_card_does_not_run(self) -> None:
        result, _, _, decision = self.go("echo denied", "unrestricted", answer="deny")
        self.assertEqual((result, decision), (None, "denied:denied by user"))

    def test_unattended_a_deny_rule_stays_denied(self) -> None:
        result, _, responder, decision = self.go("echo denied", "unrestricted", attended=False)
        self.assertEqual((result, decision, self.cards(responder)), (None, "denied:rule", []))

    def test_session_grants_do_not_skip_the_deny_card(self) -> None:
        responder = Responder(ApprovalBroker(2), answer="approve")
        responder.broker.session_allows = lambda *args: True  # type: ignore[method-assign]
        context = responder.context()
        context.approval_mode = "unrestricted"
        with run_context(context):
            self.session().run("terminal", "echo denied", "echo denied")
        self.assertEqual(len(self.cards(responder)), 1)


class FloorTests(ModeCase):
    def test_hardline_and_protected_win_in_every_mode_and_attendance(self) -> None:
        review = reviewer("approve")
        for mode in ("manual", "normal", "smart", "unrestricted"):
            for attended in (True, False):
                with self.subTest(mode=mode, attended=attended):
                    result, denial, responder, decision = self.go(HARDLINE, mode, attended=attended, review=review)
                    self.assertEqual((result, decision, self.cards(responder)), (None, "hardline", []))
                    self.assertIn("hardline", denial)
        self.assertEqual(review.calls, [])

    def test_protected_paths_win_in_unrestricted(self) -> None:
        from src.terminal.policy import Assessment

        responder = Responder(ApprovalBroker(2))
        context = responder.context()
        context.approval_mode = "unrestricted"
        with run_context(context):
            result, denial = self.session().run(
                "terminal", "cat key", "cat key", assessment=Assessment("protected", "an ssh key"),
            )
        self.assertIsNone(result)
        self.assertIn("protected", denial)


class MatrixTests(ModeCase):
    """Every mode x verdict x attendance: (runs, card shown, audit decision)."""

    EXPECTED = {
        # (mode, command): (attended, unattended)
        ("manual", "echo allowed"): ((True, 1, "approved"), (False, 0, "denied:unattended")),
        ("manual", "echo asked"): ((True, 1, "approved"), (False, 0, "denied:unattended")),
        ("manual", "echo denied"): ((False, 0, "denied:rule"), (False, 0, "denied:rule")),
        ("normal", "echo allowed"): ((True, 0, "auto:rule"), (True, 0, "auto:rule")),
        ("normal", "echo asked"): ((True, 1, "approved"), (False, 0, "denied:unattended")),
        ("normal", "echo denied"): ((False, 0, "denied:rule"), (False, 0, "denied:rule")),
        ("smart", "echo allowed"): ((True, 0, "auto:rule"), (True, 0, "auto:rule")),
        ("smart", "echo asked"): ((True, 0, "approved:reviewer"), (True, 0, "approved:reviewer")),
        ("smart", "echo denied"): ((False, 0, "denied:rule"), (False, 0, "denied:rule")),
        ("unrestricted", "echo allowed"): ((True, 0, "auto:rule"), (True, 0, "auto:rule")),
        ("unrestricted", "echo asked"): ((True, 0, "auto:unrestricted"), (True, 0, "auto:unrestricted")),
        ("unrestricted", "echo denied"): ((True, 1, "approved:unrestricted-deny-card"), (False, 0, "denied:rule")),
    }

    def test_matrix(self) -> None:
        for (mode, command), outcomes in self.EXPECTED.items():
            for attended, (runs, cards, decision) in zip((True, False), outcomes):
                with self.subTest(mode=mode, command=command, attended=attended):
                    result, _, responder, got = self.go(command, mode, attended=attended, review=reviewer("approve"))
                    self.assertEqual((result is not None, len(self.cards(responder)), got), (runs, cards, decision))


class ModeIsReadAtDecisionTimeTests(ModeCase):
    def test_a_change_during_the_run_applies_to_the_next_action(self) -> None:
        current = {"mode": "normal"}
        responder = Responder(ApprovalBroker(2))
        context = responder.context()
        context.approval_mode_now = lambda: current["mode"]  # type: ignore[assignment]
        with run_context(context):
            session = self.session()
            session.run("terminal", "echo allowed", "echo allowed")
            self.assertEqual(len(self.cards(responder)), 0)
            current["mode"] = "manual"
            session.run("terminal", "echo allowed", "echo allowed")
        self.assertEqual(len(self.cards(responder)), 1)


if __name__ == "__main__":
    unittest.main()
