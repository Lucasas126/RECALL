"""The first three migrations on small hand-made trees (the full upgrade is in test_upgrade_fixture)."""

import importlib
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from src.migrations.context import MigrationContext
from src.migrations.errors import MigrationError


REAL_TASK = {  # fields every writer sets
    "id": "a1b2c3d4e5f6", "status": "done", "created_at": "2026-01-01T10:00:00+00:00",
    "parent": {"agent_id": "nova", "chat_id": "c1"}, "child": {"agent_id": "nova", "chat_id": None},
}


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
        self.assertEqual(summary, {"agent_files_changed": 1})
        self.assertEqual(path.read_text(), "id: nova\nname: Nova\ndream:\n  # nightly\n  max_minutes: 8\n")

    def test_dream_on_only_drops_the_key(self):
        path = self.agent("id: nova\nname: Nova\ndream:\n  enabled: true\n  daily_at: '22:30'\nterminal: {}\n")
        self.run_twice("0002_dream_schedule_enabled")
        self.assertEqual(yaml.safe_load(path.read_text())["dream"], {"daily_at": "22:30"})
        self.assertIn("terminal: {}", path.read_text())

    def dream_case(self, before: str, after: str) -> None:
        path = self.agent(before)
        summary = self.run_twice("0002_dream_schedule_enabled")
        self.assertEqual(summary, {"agent_files_changed": 1})
        self.assertEqual(path.read_bytes().decode(), after)

    def test_dream_flow_style_keeps_everything_else(self):
        self.dream_case(
            "# top\nid: nova  # who\ndream: {enabled: false, cron: '0 22 * * *', tools: [web]}  # end\nname: 'Nova'\n",
            "# top\nid: nova  # who\ndream: {tools: [web]}  # end\nname: 'Nova'\n",
        )

    def test_dream_flow_style_last_and_only_pair(self):
        self.dream_case("dream: {tools: [web], enabled: true}\n", "dream: {tools: [web]}\n")
        self.setUp()
        self.dream_case("dream: { enabled: true }\nname: Nova\n", "dream: {  }\nname: Nova\n")

    def test_dream_empty_remaining_block_becomes_empty_mapping_and_keeps_comments(self):
        self.dream_case(
            "id: nova\ndream:  # schedule\n  # why\n  enabled: false\n  every_hours: 6  # six\nname: Nova\n",
            "id: nova\ndream: {}  # schedule\n  # why\nname: Nova\n",
        )

    def test_dream_quoted_keys(self):
        self.dream_case(
            "'dream':\n  \"enabled\": false\n  'cron': '0 22 * * *'\n  \"max_minutes\": 8\n",
            "'dream':\n  \"max_minutes\": 8\n",
        )

    def test_dream_comments_outside_and_inside(self):
        self.dream_case(
            "# header\nid: nova\n\n# before dream\ndream:\n  # first\n  enabled: true  # drop me\n"
            "  # second\n  daily_at: '22:30'\n\n# after\nterminal: {}\n",
            "# header\nid: nova\n\n# before dream\ndream:\n  # first\n  # second\n  daily_at: '22:30'\n\n# after\nterminal: {}\n",
        )

    def test_dream_crlf_is_preserved(self):
        self.dream_case(
            "id: nova\r\ndream:\r\n  enabled: false\r\n  cron: '0 1 * * *'\r\n  tools: [web]\r\nname: Nova\r\n",
            "id: nova\r\ndream:\r\n  tools: [web]\r\nname: Nova\r\n",
        )

    def test_dream_multiline_value_of_a_dropped_key(self):
        self.dream_case(
            "dream:\n  enabled: false\n  cron: >-\n    0 22\n    * * *\n  tools:\n    - web\nafter: 1\n",
            "dream:\n  tools:\n    - web\nafter: 1\n",
        )

    def test_anchors_elsewhere_are_kept(self):
        self.dream_case(
            "base: &b {tools: [web]}\nother: *b\ndream:\n  enabled: false\n  every_hours: 6\n  tools: [web]\n",
            "base: &b {tools: [web]}\nother: *b\ndream:\n  tools: [web]\n",
        )

    def test_unsafe_files_stop_before_any_write(self):
        good = self.agent("id: nova\ndream:\n  enabled: true\n  every_hours: 6\n")
        other = self.config / "user-a" / "agents" / "sage.yaml"
        for name, text in {
            "anchor": "x: &d {enabled: false, every_hours: 6}\ndream: *d\n",
            "anchor in block": "dream:\n  enabled: &e false\n  every_hours: 6\n",
            "merge": "base: &b {enabled: false, cron: x}\ndream:\n  <<: *b\n  enabled: false\n",
        }.items():
            with self.subTest(name):
                other.write_text(text, encoding="utf-8")
                before = good.read_bytes()
                with self.assertRaises(MigrationError):
                    _migration("0002_dream_schedule_enabled").apply(self.ctx)
                self.assertEqual(good.read_bytes(), before)
                self.assertEqual(other.read_text(), text)

    def test_agent_without_enabled_is_untouched(self):
        text = "id: nova\nname: Nova\n# keep\ndream:\n  every_hours: 6\n"
        path = self.agent(text)
        _migration("0002_dream_schedule_enabled").apply(self.ctx)
        self.assertEqual(path.read_text(), text)

    def test_tasks_held_becomes_pending(self):
        folder = self.data / "user-a" / ".tasks"
        folder.mkdir(parents=True)
        for name, state in (("a1b2c3d4e5f6", "held"), ("0f1e2d3c4b5a", "claimed")):
            (folder / f"{name}.json").write_text(json.dumps({**REAL_TASK, "id": name, "wake": {"state": state}}))
        (folder / ".state.json").write_text('{"launch_blocked_until": 1}')
        self.assertEqual(self.run_twice("0003_tasks_held_to_pending"), {"task_files_changed": 1})
        self.assertEqual(self.ctx.read_json(folder / "a1b2c3d4e5f6.json")["wake"]["state"], "pending")  # held write, read back
        self.assertEqual(json.loads((folder / "0f1e2d3c4b5a.json").read_text())["wake"]["state"], "claimed")

    def test_tasks_migration_ignores_files_that_are_not_task_records(self):
        folder = self.data / "user-a" / ".tasks"
        folder.mkdir(parents=True)
        others = {
            ".state.json": '{"wake": {"state": "held"}}', "notes.json": '{"wake": {"state": "held"}}',
            "task-0001.json": '{"wake": {"state": "held"}}', "a1b2c3d4e5f6.cmd.jsonl": "not json\n",
            "0f1e2d3c4b5a.json.bak-m0003": '{"wake": {"state": "held"}}', "broken.json": "{not json",
        }
        for name, text in others.items():
            (folder / name).write_text(text)
        (folder / "123456789abc.json").write_text(json.dumps({**REAL_TASK, "id": "123456789abc", "wake": {"state": "held"}}))
        self.assertEqual(self.run_twice("0003_tasks_held_to_pending"), {"task_files_changed": 1})
        for name, text in others.items():
            self.assertEqual((folder / name).read_text(), text, name)

    def test_tasks_migration_keeps_other_wake_states_and_non_object_records(self):
        folder = self.data / "user-a" / ".tasks"
        folder.mkdir(parents=True)
        texts = {"aaaaaaaaaaaa": "[]", "bbbbbbbbbbbb": '{"wake": null}', "cccccccccccc": '{"wake": {"state": "consumed"}}',
                 "dddddddddddd": '{"id": "dddddddddddd"}'}
        for name, text in texts.items():
            (folder / f"{name}.json").write_text(text)
        self.assertEqual(self.run_twice("0003_tasks_held_to_pending"), {"task_files_changed": 0})
        for name, text in texts.items():
            self.assertEqual((folder / f"{name}.json").read_text(), text)

    def test_malformed_held_records_stay_byte_for_byte_and_valid_ones_are_readable(self):
        from src.service.tasks import TaskStore

        store = TaskStore(self.data)
        folder = store.folder("user-a")
        bad = {  # held, but the store would skip them: not migrated
            "aaaaaaaaaaaa": '{"id": "aaaaaaaaaaaa", "status": "done", "wake": {"state": "held"}}',  # no created_at
            "bbbbbbbbbbbb": '{"id": "bbbbbbbbbbbb", "status": 7, "created_at": "x", "wake": {"state": "held"}}',
            "cccccccccccc": '[{"wake": {"state": "held"}}]',
            "dddddddddddd": json.dumps({**REAL_TASK, "id": "dddddddddddd", "parent": {"agent_id": "nova"}, "wake": {"state": "held"}}),  # no chat
            "eeeeeeeeeeee": json.dumps({**REAL_TASK, "id": "eeeeeeeeeeee", "parent": None, "wake": {"state": "held"}}),
        }
        for name, text in bad.items():
            (folder / f"{name}.json").write_text(text)
        for name, wake in (("0f1e2d3c4b5a", '{"state": "held"}'), ("123456789abc", "null"), ("fedcba987654", '{"state": "held"}')):
            record = {**REAL_TASK, "id": name, "wake": json.loads(wake)}
            (folder / f"{name}.json").write_text(json.dumps(record))
        self.assertEqual(self.run_twice("0003_tasks_held_to_pending"), {"task_files_changed": 2})
        self.assertEqual(set(self.ctx.held), {folder / "0f1e2d3c4b5a.json", folder / "fedcba987654.json"})  # nothing else is written
        for path, (text, _first) in self.ctx.held.items():  # the runner swaps these in; do it here to read them back
            path.write_text(text)
        for name, text in bad.items():
            self.assertEqual((folder / f"{name}.json").read_text(), text)
        listed = {r["id"]: r for r in store.list("user-a")}
        self.assertEqual(set(listed), {"0f1e2d3c4b5a", "123456789abc", "fedcba987654"})
        self.assertEqual(listed["0f1e2d3c4b5a"]["wake"], {"state": "pending"})
        self.assertNotIn("wake", listed["123456789abc"])  # null reads as absent
        self.assertEqual(store.get("user-a", "fedcba987654")["wake"], {"state": "pending"})


if __name__ == "__main__":
    unittest.main()
