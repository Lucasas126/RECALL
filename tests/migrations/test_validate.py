import tempfile
import unittest
from pathlib import Path

from src.migrations.validate import validate_config
from tests.support.admin_helpers import USER_YAML
from tests.support.auth_helpers import TEST_PASSWORD_HASH

AGENT_YAML = "id: bot\nname: Bot\n"


class ValidateConfigTests(unittest.TestCase):
    def make(self, agent_yaml=AGENT_YAML, preferences=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = Path(tmp.name) / "config"
        (config / "user-a" / "agents").mkdir(parents=True)
        (config / "user-a" / "user.yaml").write_text(USER_YAML.format(hash=TEST_PASSWORD_HASH))
        (config / "user-a" / "agents" / "bot.yaml").write_text(agent_yaml)
        if preferences is not None:
            (config / "user-a" / "preferences.json").write_text(preferences)
        return config, Path(tmp.name) / "data"

    def test_valid_tree_has_no_problems(self):
        config, data = self.make(preferences='{"accent": "orange"}')
        self.assertEqual(validate_config(config, data), [])

    def test_bad_agent_is_reported(self):
        config, data = self.make(agent_yaml="id: bot\nunknown_key: 1\n")
        problems = validate_config(config, data)
        self.assertTrue(any(p.startswith("user-a/agents/bot.yaml") for p in problems), problems)

    def test_bad_preferences_are_reported(self):
        config, data = self.make(preferences='{"accent": 5')
        problems = validate_config(config, data)
        self.assertTrue(any(p.startswith("user-a/preferences.json") for p in problems), problems)

    def test_missing_listed_agent_is_reported(self):
        config, data = self.make()
        (config / "user-a" / "agents" / "bot.yaml").unlink()
        problems = validate_config(config, data)
        self.assertTrue(any("lists agent 'bot'" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
