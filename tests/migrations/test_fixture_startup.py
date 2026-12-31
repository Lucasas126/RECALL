"""Startup regression: the old-release fixtures are migrated, then the real web app starts on them."""

import json
import shutil
import tempfile
import unittest
from time import monotonic, sleep
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.migrations.runner import run_pending
from src.service.chat import ChatService
from src.service.tasks import TaskManager
from src.web.app import create_app

FIXTURES = Path(__file__).parent / "fixtures"
CONFIG_TARGETS = (
    "src.service.chat.CONFIG_DIR", "src.config.loader.CONFIG_DIR", "src.config.settings.CONFIG_DIR",
    "src.web.app.CONFIG_DIR",
)
DATA_TARGETS = ("src.service.chat.DATA_DIR", "src.config.loader.DATA_DIR", "src.core.sources.registry.DATA_DIR", "src.web.app.DATA_DIR")


class FixtureStartupTests(unittest.TestCase):
    def start(self, name: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config, data = Path(tmp.name) / "config", Path(tmp.name) / "data"
        shutil.copytree(FIXTURES / name / "config", config)
        shutil.copytree(FIXTURES / name / "data", data)
        run_pending(config, data)
        for target, value in [*((t, config) for t in CONFIG_TARGETS), *((t, data) for t in DATA_TARGETS)]:
            try:
                patcher = patch(target, value)
                patcher.start()
            except AttributeError:
                continue
            self.addCleanup(patcher.stop)
        return data

    def started(self, name: str, extra: dict | None = None) -> dict:
        """Migrate the fixture (plus `extra` task files), start the real app on it and return the fixture task as stored."""
        data = self.start(name)
        for task_id, text in (extra or {}).items():
            (data / "user-a" / ".tasks" / f"{task_id}.json").write_text(text)
        with patch.object(TaskManager, "start_poller"), patch.object(ChatService, "start_media_migration"):
            with TestClient(create_app()) as client:
                manager = TaskManager(ChatService(), data)
                deadline = monotonic() + 5
                while monotonic() < deadline and manager.store.get("user-a", "a1b2c3d4e5f6")["wake"]["state"] != "orphaned":
                    sleep(0.05)
                return manager.store.get("user-a", "a1b2c3d4e5f6")

    def test_every_fixture_starts_the_app_and_its_result_is_not_left_pending(self):
        for name in ("v0_13", "v0_14"):
            with self.subTest(name):
                record = self.started(name)
                self.assertEqual(record["wake"]["state"], "orphaned")  # the fixture's parent chat does not exist: told to nobody

    def test_a_null_wake_record_beside_the_fixture_does_not_stop_the_startup(self):
        record = {"id": "0f1e2d3c4b5a", "status": "done", "created_at": "2026-01-02T10:00:00+00:00", "wake": None,
                  "parent": {"agent_id": "nova", "chat_id": "chat-example"}, "child": {"agent_id": "nova", "chat_id": None}}
        self.started("v0_14", {record["id"]: json.dumps(record)})

    def test_a_record_without_a_parent_is_skipped_and_does_not_stop_the_startup(self):
        text = json.dumps({"id": "0f1e2d3c4b5a", "status": "done", "created_at": "2026-01-02T10:00:00+00:00", "wake": {"state": "pending"}})
        self.assertEqual(self.started("v0_14", {"0f1e2d3c4b5a": text})["wake"]["state"], "orphaned")


if __name__ == "__main__":
    unittest.main()
