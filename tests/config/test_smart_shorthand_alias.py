"""TEMPORARY: `approvals: smart` was renamed `dangerous`; the old value loads (with a warning) for one release.

Delete this file together with `AgentTerminalBackend._deprecated_smart` in the next release."""
import unittest

from src.config.models import AgentTerminalBackend


class SmartShorthandAliasTests(unittest.TestCase):
    def test_smart_loads_as_dangerous_and_warns(self) -> None:
        with self.assertLogs("recall.config", level="WARNING") as logs:
            backend = AgentTerminalBackend(approvals="smart")
        self.assertEqual(backend.approvals, "dangerous")
        self.assertIn("deprecated", logs.output[0])

    def test_current_values_are_untouched_and_silent(self) -> None:
        for value in ("manual", "dangerous", "off"):
            self.assertEqual(AgentTerminalBackend(approvals=value).approvals, value)

    def test_other_values_are_still_rejected(self) -> None:
        with self.assertRaises(ValueError):
            AgentTerminalBackend(approvals="auto")


if __name__ == "__main__":
    unittest.main()
