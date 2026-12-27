"""Upgrade test: a configuration tree as RECALL 0.13 wrote it (fictional data) is migrated and still loads."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from src.config.agents import AgentStore
from src.config.preferences import UserPreferencesStore
from src.migrations.registry import discover
from src.migrations.runner import run_pending
from src.migrations.state import read_state
from src.migrations.validate import validate_config

FIXTURE = Path(__file__).parent / "fixtures" / "v0_13"
# Files no migration touches: they must come out byte-identical (user.yaml keeps its hand-written comments).
UNTOUCHED = (
    "user-a/user.yaml", "user-b/user.yaml", "user-a/openrouter-favorites.json",
    "user-a/git-project-pins.json", "user-a/model-profiles.json",
)


class UpgradeFixtureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config, self.data = Path(tmp.name) / "config", Path(tmp.name) / "data"
        shutil.copytree(FIXTURE / "config", self.config)
        shutil.copytree(FIXTURE / "data", self.data)
        self.result = run_pending(self.config, self.data)

    def test_fixture_is_a_real_old_install(self):
        self.assertEqual(self.result.from_version, 0)
        self.assertFalse(self.result.fresh)  # users exist: stamped by running, not as a fresh install
        self.assertEqual(read_state(self.config).version, len(discover()))

    def test_real_validator_passes(self):
        self.assertEqual(validate_config(self.config, self.data), [])

    def test_untouched_files_are_byte_identical(self):
        for name in UNTOUCHED:
            self.assertEqual((self.config / name).read_bytes(), (FIXTURE / "config" / name).read_bytes(), name)
        self.assertIn("# approval stays strict", (self.config / "user-a" / "user.yaml").read_text())

    def test_preferences_keep_their_values(self):
        prefs = UserPreferencesStore(self.config)
        a, b = prefs.get("user-a"), prefs.get("user-b")
        self.assertEqual((a.language, a.theme, a.accent, a.background_dark), ("es", "dark", "orange", "#101820"))
        self.assertEqual((a.show_thinking, a.notify_sound), (False, True))
        self.assertEqual((b.theme, b.accent), ("light", "orange"))

    def test_dream_schedules_keep_their_meaning(self):
        store = AgentStore(self.config, self.data)
        nova, sage = store.load("user-a", "nova"), store.load("user-a", "sage")
        self.assertFalse(nova.dream.scheduled)  # `enabled: false` switched it off
        self.assertEqual(nova.dream.max_minutes, 8)
        self.assertEqual((sage.dream.daily_at, sage.dream.scheduled), ("22:30", True))
        self.assertFalse(store.load("user-b", "sage").dream.scheduled)
        self.assertEqual(store.load("user-a", "nova").terminal.backends["sandbox"].workdir, "~/work")

    def test_users_and_agents_are_all_present(self):
        store = AgentStore(self.config, self.data)
        self.assertEqual(store.user("user-a").agents, ["nova", "sage"])
        self.assertEqual(store.user("user-b").agents, ["sage"])

    def test_legacy_keys_are_gone_from_the_files(self):
        if len(discover()) < 3:  # TODO(step 3): drop this guard once migrations 0001-0003 exist
            self.skipTest("migrations 0001-0003 do not exist yet; the read-time shims still hide the legacy keys")
        for user in ("user-a", "user-b"):
            raw = json.loads((self.config / user / "preferences.json").read_text())
            self.assertNotIn("background_color", raw)
            self.assertNotIn("background_mode", raw)
            self.assertNotEqual(raw.get("accent"), "gold")
        for path in (self.config / "user-a" / "agents" / "nova.yaml", self.config / "user-a" / "agents" / "sage.yaml",
                     self.config / "user-b" / "agents" / "sage.yaml"):
            self.assertNotIn("enabled", yaml.safe_load(path.read_text())["dream"], path)
        nova = yaml.safe_load((self.config / "user-a" / "agents" / "nova.yaml").read_text())["dream"]
        self.assertNotIn("every_hours", nova)
        task = json.loads((self.data / "user-a" / ".tasks" / "task-0001.json").read_text())
        self.assertEqual(task["wake"]["state"], "pending")
        self.assertTrue((self.data / "user-a" / ".tasks" / "task-0001.json.bak-m0003").exists())


if __name__ == "__main__":
    unittest.main()
