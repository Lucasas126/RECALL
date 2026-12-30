"""Malformed task records are skipped (and the migration leaves them alone) while valid tasks keep working."""

import importlib
import json
import logging
import tempfile
import unittest
from pathlib import Path

from src.migrations.context import MigrationContext
from src.service.tasks import TaskStore

ROUTE = {"parent": {"agent_id": "nova", "chat_id": "c1"}, "child": {"agent_id": "nova", "chat_id": None}}
GOOD = {**ROUTE, "id": "a1b2c3d4e5f6", "status": "running", "created_at": "2026-01-01T10:00:00+00:00", "wake": {"state": "pending"}}
HELD = {**ROUTE, "id": "0f1e2d3c4b5a", "status": "done", "created_at": "2026-01-02T10:00:00+00:00", "wake": {"state": "held"}}
OLD = {**ROUTE, "id": "111111111111", "status": "done", "created_at": "2026-01-03T10:00:00+00:00"}  # no wake: a valid old shape
SECRET = "do-not-log-this-text"

BAD: dict[str, bytes] = {
    "aaaaaaaaaaaa": b"[1]",
    "bbbbbbbbbbbb": b'"text"',
    "cccccccccccc": b"null",
    "dddddddddddd": b"\xff\xfe" + SECRET.encode(),
    "eeeeeeeeeeee": b"{not json " + SECRET.encode(),
    "ffffffffffff": json.dumps({"id": "ffffffffffff", "status": "done", "note": SECRET}).encode(),  # no created_at
    "999999999999": json.dumps({"id": "999999999999", "status": 3, "created_at": "x", "note": SECRET}).encode(),
    "888888888888": json.dumps({**ROUTE, "id": "888888888888", "status": "done", "created_at": "x", "wake": [SECRET]}).encode(),
    "777777777777": json.dumps({"id": "777777777777", "status": "done", "created_at": "x", "note": SECRET}).encode(),  # no parent
    "666666666666": json.dumps({**ROUTE, "parent": {"agent_id": "nova"}, "id": "666666666666", "status": "done", "created_at": "x"}).encode(),
    "555555555555": json.dumps({**ROUTE, "parent": [SECRET], "id": "555555555555", "status": "done", "created_at": "x"}).encode(),
    "444444444444": json.dumps({**ROUTE, "child": None, "id": "444444444444", "status": "done", "created_at": "x"}).encode(),
}


class MalformedTaskRecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = TaskStore(self.root)
        self.folder = self.store.folder("user-a")
        for record in (GOOD, HELD, OLD):
            (self.folder / f"{record['id']}.json").write_text(json.dumps(record))
        for name, data in BAD.items():
            (self.folder / f"{name}.json").write_bytes(data)

    def test_list_skips_malformed_and_keeps_valid(self):
        self.assertEqual([r["id"] for r in self.store.list("user-a")], [GOOD["id"], HELD["id"], OLD["id"]])

    def test_get_skips_malformed(self):
        for name in BAD:
            with self.subTest(name):
                self.assertIsNone(self.store.get("user-a", name))
        self.assertEqual(self.store.get("user-a", GOOD["id"]), GOOD)
        self.assertEqual(self.store.get("user-a", HELD["id"])["wake"], {"state": "pending"})  # `held` reads as pending

    def test_original_bytes_are_kept(self):
        self.store.list("user-a")
        for name, data in BAD.items():
            self.assertEqual((self.folder / f"{name}.json").read_bytes(), data)

    def test_warning_names_the_file_only_and_is_not_repeated(self):
        with self.assertLogs("recall.tasks", level="WARNING") as logs:
            for _ in range(3):
                self.store.list("user-a")
        text = "\n".join(logs.output)
        self.assertNotIn(SECRET, text)
        for name in BAD:
            self.assertNotIn(f"{name}.json", text)  # the event is fixed: no file name, no contents
        self.assertEqual(text.count("tasks.record.corrupt"), len(BAD))  # once per file, not once per listing

    def test_repaired_file_is_read_again(self):
        self.store.list("user-a")
        fixed = dict(GOOD, id="aaaaaaaaaaaa", created_at="2026-01-04T10:00:00+00:00")
        (self.folder / "aaaaaaaaaaaa.json").write_text(json.dumps(fixed))
        self.assertIn("aaaaaaaaaaaa", [r["id"] for r in self.store.list("user-a")])

    def test_null_wake_reads_as_an_absent_one(self):
        (self.folder / "999000000000.json").write_text(json.dumps({**OLD, "id": "999000000000", "wake": None}))
        self.assertNotIn("wake", self.store.get("user-a", "999000000000"))

    def test_state_file_is_not_checked_as_a_task(self):
        self.store._state_path("user-a").write_text('{"launch_blocked_until": 1}')
        self.assertEqual(self.store._state("user-a"), {"launch_blocked_until": 1})


class MigrationMalformedTests(unittest.TestCase):
    def test_migration_skips_malformed_and_converts_held(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config, data = Path(tmp.name) / "config", Path(tmp.name) / "data"
        config.mkdir()
        folder = data / "user-a" / ".tasks"
        folder.mkdir(parents=True)
        (folder / f"{HELD['id']}.json").write_text(json.dumps(HELD))
        for name, raw in BAD.items():
            (folder / f"{name}.json").write_bytes(raw)
        ctx = MigrationContext(config, data, "test")
        migration = importlib.import_module("src.migrations.0003_tasks_held_to_pending")
        with self.assertLogs("recall.migrations", level="WARNING") as logs:
            self.assertEqual(migration.apply(ctx), {"task_files_changed": 1})
        text = "\n".join(logs.output)
        self.assertNotIn(SECRET, text)
        self.assertEqual(text.count("migrations.task_record.skipped"), len(BAD))  # one fixed event per skipped file
        for name in BAD:
            self.assertNotIn(name, text)
        self.assertEqual(ctx.read_json(folder / f"{HELD['id']}.json")["wake"]["state"], "pending")
        for name, raw in BAD.items():
            self.assertEqual((folder / f"{name}.json").read_bytes(), raw)

    def test_permission_errors_are_not_masked(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / "data" / "user-a" / ".tasks"
        folder.mkdir(parents=True)
        (folder / f"{HELD['id']}.json").write_text(json.dumps(HELD))
        ctx = MigrationContext(Path(tmp.name) / "config", Path(tmp.name) / "data", "test")
        migration = importlib.import_module("src.migrations.0003_tasks_held_to_pending")
        original = ctx.read_text
        ctx.read_text = lambda path: (_ for _ in ()).throw(PermissionError("denied"))
        with self.assertRaises(PermissionError):
            migration.apply(ctx)
        ctx.read_text = original


if __name__ == "__main__":
    unittest.main()
