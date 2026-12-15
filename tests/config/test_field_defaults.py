from __future__ import annotations

import unittest

from tests.config import test_user_preferences as preferences_tests

from src.config.field_defaults import agent_defaults, field_spec
from src.config.models import AgentTerminalConfig, ChatConfig, DreamConfig
from src.config.preferences import UserPreferences
from src.config.settings import ASSOC, ORCHESTRATOR
from src.core.sources.conversations import DEFAULT_DISPOSABLE_RETENTION_DAYS


class FieldDefaultsTests(unittest.TestCase):
    def test_specs_come_from_the_models(self) -> None:
        defaults = agent_defaults()
        for section, model in (("chat_config", ChatConfig), ("dream", DreamConfig), ("terminal", AgentTerminalConfig)):
            for name, spec in defaults[section].items():
                with self.subTest(field=f"{section}.{name}"):
                    info = model.model_fields[name]
                    self.assertEqual(spec["default"], info.default)
                    self.assertEqual(spec, field_spec(model, name))
        self.assertEqual(defaults["dream"]["max_tokens"], {"default": 500_000, "min": 0, "max": None})
        self.assertEqual(defaults["dream"]["max_minutes"], {"default": 5, "min": 1, "max": None})
        self.assertNotIn("conversation_messages_retained", defaults["chat_config"])
        self.assertEqual(defaults["compaction"]["trigger"], {"default": 50, "min": 1, "max": None})
        self.assertEqual(defaults["compaction"]["model"]["default"], "claude_subscription:haiku")
        self.assertEqual(defaults["terminal"]["timeout_seconds"], {"default": 60, "min": 1, "max": None})

    def test_memory_limits_and_task_text_specs(self) -> None:
        from src.config.models import MemoryLimits

        defaults = agent_defaults(memory=MemoryLimits(memory_chars=700))
        self.assertEqual(defaults["memory_limits"]["memory_chars"], {"default": 700, "min": 1, "max": None})
        self.assertIsNone(defaults["memory_limits"]["soul_chars"]["max"])
        self.assertEqual(defaults["delegation"]["task_text_max_chars"], {"default": 20_000, "min": 0, "max": None})

    def test_bounds_are_enforced_by_the_models(self) -> None:
        for model, name, valid, invalid in (
            (DreamConfig, "every_hours", (1, 720, 100_000), (0,)),
            (ChatConfig, "reasoning_tokens", (1,), (0,)),
        ):
            for value in valid:
                model.model_validate({name: value})
            for value in invalid:
                with self.subTest(field=name, value=value), self.assertRaises(ValueError):
                    model.model_validate({name: value})


class PreferencesDefaultsWebTests(unittest.TestCase):
    setUp = preferences_tests.UserPreferencesWebTests.setUp

    def test_preferences_carry_the_effective_defaults_and_bounds(self) -> None:
        defaults = self.client.get(self.url).json()["defaults"]
        self.assertEqual(defaults["associative_max_matches"], {"default": ASSOC.top_n, "min": 1, "max": None})
        self.assertEqual(defaults["disposable_retention_days"], {"default": DEFAULT_DISPOSABLE_RETENTION_DAYS, "min": 1, "max": None})
        self.assertEqual(defaults["paste_as_file_chars"], {"default": 5000, "min": 0, "max": None})
        self.assertEqual(defaults["paste_as_file_lines"], {"default": 50, "min": 0, "max": None})
        self.assertEqual(defaults["orchestrator"], ORCHESTRATOR.enabled)
        self.assertEqual(defaults["language"], "es")  # user-one is configured in es-ES
        self.assertEqual((defaults["theme"], defaults["show_thinking"], defaults["core_agent_id"]), ("system", True, None))
        self.assertIs(defaults["show_agent_avatar"], True)
        self.assertIs(defaults["auto_fold_steps"], True)
        self.assertIs(defaults["early_voice_transcription"], False)
        self.assertEqual((defaults["date_order"], defaults["time_format"]), ("dmy", "24h"))
        self.assertIn("default_agent_id", defaults)  # nullable: null means the first agent
        self.assertIsNone(defaults["default_agent_id"])
        self.assertEqual(defaults["default_llm_model"], "openai/gpt-4o-mini")
        self.assertEqual([agent["id"] for agent in defaults["agents"]], ["agent-a", "agent-b"])

    def test_bounds_match_the_preferences_model(self) -> None:
        defaults = self.client.get(self.url).json()["defaults"]
        for key in ("associative_max_matches", "disposable_retention_days", "paste_as_file_chars", "paste_as_file_lines"):
            spec = defaults[key]
            UserPreferences.model_validate({key: spec["min"]})
            self.assertIsNone(spec["max"])
            UserPreferences.model_validate({key: 10_000_000})
            for bad in (spec["min"] - 1,):
                with self.subTest(key=key, value=bad), self.assertRaises(ValueError):
                    UserPreferences.model_validate({key: bad})

    def test_saving_null_resets_a_setting_to_its_default(self) -> None:
        saved = self.client.patch(self.url, json={"disposable_retention_days": 7, "default_llm_model": None}).json()
        self.assertEqual(saved["disposable_retention_days"], 7)
        self.assertEqual(saved["default_llm_model"], "openai/gpt-4o-mini")
        reset = self.client.patch(self.url, json={"disposable_retention_days": None}).json()
        self.assertIsNone(reset["disposable_retention_days"])
        self.assertNotIn('"disposable_retention_days": 7', self.path.read_text(encoding="utf-8"))

    def test_agent_defaults_endpoint(self) -> None:
        response = self.client.get("/api/agents/defaults")
        self.assertEqual(response.status_code, 200)
        from src.service.chat import AGENT_MAX_TOOL_HOPS, SUBAGENTS
        self.assertEqual(response.json(), agent_defaults(max_tool_hops=AGENT_MAX_TOOL_HOPS, subagents=SUBAGENTS))
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/agents/defaults").status_code, 401)

    def test_agent_defaults_follow_the_application_settings(self) -> None:
        from unittest import mock

        from src.config.models import SubagentSettings
        for hops, timeout, tokens in ((37, 900, 0), (12, 120, 50_000)):
            subagents = SubagentSettings(max_parallel_per_parent=3, timeout_seconds=timeout, max_tokens=tokens)
            with self.subTest(hops=hops), mock.patch("src.service.chat.AGENT_MAX_TOOL_HOPS", hops), \
                    mock.patch("src.service.chat.SUBAGENTS", subagents):
                body = self.client.get("/api/agents/defaults").json()
            self.assertEqual(body["chat_config"]["max_tool_hops"], {"default": hops, "min": 1, "max": None})
            self.assertEqual(body["delegation"]["max_parallel"]["default"], 3)
            self.assertEqual(body["delegation"]["timeout_seconds"]["default"], timeout)
            self.assertEqual(body["delegation"]["max_tokens"]["default"], tokens)
            self.assertEqual(body["delegation"]["max_tokens"], {"default": tokens, "min": 1, "max": None})

    def test_model_defaults_alone_stay_empty_for_application_fields(self) -> None:
        self.assertIsNone(agent_defaults()["chat_config"]["max_tool_hops"]["default"])


class RemovedSubagentKeyTests(unittest.TestCase):
    def test_the_removed_wake_cap_in_an_old_settings_file_is_ignored(self) -> None:
        from src.config.models import SubagentSettings

        with self.assertLogs("src.config.models", "WARNING"):
            settings = SubagentSettings(max_auto_wakes=3, max_parallel_per_parent=2)
        self.assertEqual(settings.max_parallel_per_parent, 2)
        self.assertFalse(hasattr(settings, "max_auto_wakes"))
