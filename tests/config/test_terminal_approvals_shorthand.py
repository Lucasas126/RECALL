import unittest

from pydantic import ValidationError

from src.config.models import AgentTerminalBackend


class TerminalApprovalsShorthandTests(unittest.TestCase):
    def test_valid_values_load(self) -> None:
        for value in ("manual", "dangerous", "off"):
            self.assertEqual(AgentTerminalBackend(approvals=value).approvals, value)

    def test_old_smart_shorthand_is_rejected_and_lists_valid_values(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            AgentTerminalBackend(approvals="smart")
        message = str(ctx.exception)
        for value in ("manual", "dangerous", "off"):
            self.assertIn(value, message)


if __name__ == "__main__":
    unittest.main()
