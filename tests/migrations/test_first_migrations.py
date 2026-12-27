"""The first three migrations on small hand-made trees (the full upgrade is in test_upgrade_fixture)."""

import importlib
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from src.migrations.context import MigrationContext


def _migration(name: str):
    return importlib.import_module(f"src.migrations.{name}")


class FirstMigrationsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config, self.data = Path(tmp.name) / "config", Path(tmp.name) / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n", encoding="utf-8")
        self.ctx = MigrationContext(self.config, self.data, "test")

    def agent(self, text: str) -> Path:
        path = self.config / "user-a" / "agents" / "nova.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    def run_twice(self, name: str) -> dict:
        first = _migration(name).apply(self.ctx)
        self.assertEqual(_migration(name).apply(self.ctx), {key: 0 for key in first})  # idempotent
        return first

    def test_preferences(self):
        path = self.config / "user-a" / "preferences.json"
        path.write_text(json.dumps({"accent": "gold", "background_color": "#fff", "background_mode": "solid", "theme": "dark"}))
        self.assertEqual(self.run_twice("0001_preferences_legacy_background"), {"preferences_files_changed": 1})
        self.assertEqual(json.loads(path.read_text()), {"accent": "orange", "theme": "dark"})

    def test_preferences_without_legacy_keys_are_not_rewritten(self):
        path = self.config / "user-a" / "preferences.json"
        text = '{"theme":"dark"}'
        path.write_text(text)
        _migration("0001_preferences_legacy_background").apply(self.ctx)
        self.assertEqual(path.read_text(), text)

    def test_dream_off_clears_the_trigger_and_keeps_comments(self):
        path = self.agent("id: nova\nname: Nova\ndream:\n  # nightly\n  enabled: false\n  every_hours: 6\n  max_minutes: 8\n")
        summary = self.run_twice("0002_dream_schedule_enabled")
        self.assertEqual(summary["agent_files_rewritten_without_comments"], 0)
        self.assertEqual(path.read_text(), "id: nova\nname: Nova\ndream:\n  # nightly\n  max_minutes: 8\n")

    def test_dream_on_only_drops_the_key(self):
        path = self.agent("id: nova\nname: Nova\ndream:\n  enabled: true\n  daily_at: '22:30'\nterminal: {}\n")
        self.run_twice("0002_dream_schedule_enabled")
        self.assertEqual(yaml.safe_load(path.read_text())["dream"], {"daily_at": "22:30"})
        self.assertIn("terminal: {}", path.read_text())

    def test_dream_flow_style_falls_back_to_a_rewrite(self):
        path = self.agent("id: nova\nname: Nova\ndream: {enabled: false, cron: '0 22 * * *', tools: [web]}\n")
        summary = self.run_twice("0002_dream_schedule_enabled")
        self.assertEqual(summary["agent_files_rewritten_without_comments"], 1)
        self.assertEqual(yaml.safe_load(path.read_text())["dream"], {"tools": ["web"]})

    def test_agent_without_enabled_is_untouched(self):
        text = "id: nova\nname: Nova\n# keep\ndream:\n  every_hours: 6\n"
        path = self.agent(text)
        _migration("0002_dream_schedule_enabled").apply(self.ctx)
        self.assertEqual(path.read_text(), text)

    def test_tasks_held_becomes_pending(self):
        folder = self.data / "user-a" / ".tasks"
        folder.mkdir(parents=True)
        for name, state in (("t1", "held"), ("t2", "claimed")):
            (folder / f"{name}.json").write_text(json.dumps({"id": name, "wake": {"state": state}}))
        (folder / ".state.json").write_text('{"launch_blocked_until": 1}')
        self.assertEqual(self.run_twice("0003_tasks_held_to_pending"), {"task_files_changed": 1})
        self.assertEqual(self.ctx.read_json(folder / "t1.json")["wake"]["state"], "pending")  # held write, read back
        self.assertEqual(json.loads((folder / "t2.json").read_text())["wake"]["state"], "claimed")


if __name__ == "__main__":
    unittest.main()
