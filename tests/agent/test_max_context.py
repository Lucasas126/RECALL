import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.agent import agent as agent_module
from src.agent.agent import Agent


def _agent(window) -> Agent:
    agent = object.__new__(Agent)
    agent._max_context = None
    agent._max_context_failed_at = None
    agent.config = SimpleNamespace(models=SimpleNamespace(chat="vendor/model"))
    agent.provider = MagicMock()
    agent.provider.context_window.side_effect = window if isinstance(window, list) else [window] * 10
    return agent


class MaxContextTests(unittest.TestCase):
    def test_real_value_is_cached_and_asked_once(self) -> None:
        agent = _agent(128000)
        agent._ensure_max_context()
        agent._ensure_max_context()
        self.assertEqual(agent._max_context, 128000)
        agent.provider.context_window.assert_called_once_with("vendor/model")

    def test_unknown_window_stays_none_and_is_retried_after_the_delay(self) -> None:
        agent = _agent([None, 64000])
        with patch.object(agent_module, "monotonic", return_value=1000.0):
            agent._ensure_max_context()
        self.assertIsNone(agent._max_context)
        delay = agent_module.CONTEXT_WINDOW_RETRY_SECONDS
        with patch.object(agent_module, "monotonic", return_value=1000.0 + delay - 1):
            agent._ensure_max_context()  # still inside the delay: no new lookup
        self.assertIsNone(agent._max_context)
        self.assertEqual(agent.provider.context_window.call_count, 1)
        with patch.object(agent_module, "monotonic", return_value=1000.0 + delay):
            agent._ensure_max_context()
        self.assertEqual(agent._max_context, 64000)
        self.assertIsNone(agent._max_context_failed_at)
        self.assertEqual(agent.provider.context_window.call_count, 2)

    def test_claude_local_table_is_unchanged(self) -> None:
        from src.providers.claude_subscription.catalog import context_window
        model = "claude-sonnet-5-5"
        expected = context_window(model)
        self.assertTrue(expected)
        agent = _agent([expected])
        agent.config.models.chat = model
        agent._ensure_max_context()
        self.assertEqual(agent._max_context, expected)


if __name__ == "__main__":
    unittest.main()
