"""Folders a task's worker works in, recorded in the task record."""
from __future__ import annotations

from unittest.mock import Mock, patch

from tests.tasks import test_subagents_async as base
from src.service import task_git
from src.service.tasks import OBSERVE_FLUSH_SECONDS

USER = base.USER


class ObservedFolderTests(base.AsyncFixture):
    def setUp(self) -> None:
        super().setUp()
        self.child_behavior = "slow"
        self.live = self.start()
        self.addCleanup(self.finish)

    def finish(self) -> None:
        self.release_child.set()
        base.until(lambda: self.live.done.is_set())

    def observed(self) -> list[dict]:
        return self.record(self.live.task_id).get("observed", [])

    def see(self, folder: str, backend: str = "box", times: int = 1) -> None:
        for _ in range(times):
            self.manager._observe(USER, self.live.task_id, backend, folder)

    def test_many_calls_in_a_known_folder_do_not_write_every_time(self) -> None:
        self.see("proj")
        with patch.object(self.manager.store, "update", wraps=self.manager.store.update) as update:
            self.see("proj", times=200)
        self.assertEqual(update.call_count, 0)
        self.assertEqual(self.observed()[0]["count"], 1)  # the rest waits for the next flush

    def test_a_new_folder_is_written_at_once_and_counts_merge(self) -> None:
        self.see("proj", times=3)
        self.see("other")
        entries = {e["folder"]: e for e in self.observed()}
        self.assertEqual(entries["proj"]["count"], 3)
        self.assertEqual(entries["other"]["count"], 1)
        self.assertEqual(set(entries["proj"]), {"backend", "folder", "first_ts", "last_ts", "count"})

    def test_a_known_folder_is_flushed_again_after_the_interval(self) -> None:
        self.see("proj")
        self.see("proj", times=4)
        with patch("src.service.tasks.monotonic", lambda: self.live_seen_time() + OBSERVE_FLUSH_SECONDS + 1):
            self.see("proj")
        self.assertEqual(self.observed()[0]["count"], 6)

    def live_seen_time(self) -> float:
        return self.manager._live[(USER, self.live.task_id)].seen_flushed

    def test_the_cap_keeps_the_first_folders(self) -> None:
        for number in range(task_git.MAX_FOLDERS + 5):
            self.see(f"p{number}")
        entries = self.observed()
        self.assertEqual(len(entries), task_git.MAX_FOLDERS)
        self.assertEqual(entries[0]["folder"], "p0")
        self.assertNotIn(f"p{task_git.MAX_FOLDERS}", [e["folder"] for e in entries])

    def test_the_same_folder_on_two_backends_is_two_entries(self) -> None:
        self.see("proj", "one")
        self.see("proj", "two")
        self.assertEqual({(e["backend"], e["folder"]) for e in self.observed()}, {("one", "proj"), ("two", "proj")})

    def test_the_folders_survive_a_new_store_and_the_end_of_the_task(self) -> None:
        self.see("proj", times=3)
        self.release_child.set()
        self.assertTrue(base.until(lambda: self.live.done.is_set()))
        from src.service.tasks import TaskStore
        again = TaskStore(self.data).get(USER, self.live.task_id)
        self.assertEqual(again["observed"][0]["count"], 3)  # flushed at finish

    def test_a_task_of_another_user_is_not_touched(self) -> None:
        self.manager._observe("user-two", self.live.task_id, "box", "proj")
        self.assertEqual(self.observed(), [])

    def test_a_finished_task_ignores_more_folders(self) -> None:
        self.release_child.set()
        self.assertTrue(base.until(lambda: self.live.done.is_set()))
        self.see("late")
        self.assertEqual([e["folder"] for e in self.observed()], [])


class RecordFolderTests(base.unittest.TestCase):
    def test_dedup_and_pick(self) -> None:
        items: list[dict] = []
        task_git.record_folder(items, "b", "a", "t1", "t1")
        task_git.record_folder(items, "b", "a", "t2", "t3", 2)
        self.assertEqual(items, [{"backend": "b", "folder": "a", "first_ts": "t1", "last_ts": "t3", "count": 3}])
        self.assertEqual(task_git.pick(items), (None, []))


class GitFieldTests(base.AsyncFixture):
    def test_the_view_shows_cached_git_only_and_never_runs_discovery(self) -> None:
        self.child_behavior = "slow"
        live = self.start()
        self.addCleanup(lambda: (self.release_child.set(), base.until(lambda: live.done.is_set())))
        self.assertIsNone(self.service.get_task(USER, live.task_id)["git"])
        self.manager._observe(USER, live.task_id, "box", "proj")
        with patch("src.service.git_projects.discover", side_effect=AssertionError("hot path")):
            self.assertEqual(self.service.get_task(USER, live.task_id)["git"]["state"], "pending")
            self.assertEqual(self.service.list_tasks(USER, None)["tasks"][0]["git"]["state"], "pending")

    def test_resolving_caches_and_user_isolation(self) -> None:
        self.child_behavior = "slow"
        live = self.start()
        self.addCleanup(lambda: (self.release_child.set(), base.until(lambda: live.done.is_set())))
        self.manager._observe(USER, live.task_id, "box", "proj")
        answers = {"state": "ok", "project": "proj", "branch": "main", "worktree": None, "commit": "a" * 40, "resolved_at": "t"}
        panel = Mock()
        with patch("src.service.task_git.resolve_folder", return_value=answers) as resolve, \
                patch("src.service.git_projects._scope"):
            out = self.manager.resolve_git(USER, live.task_id, panel)
            self.manager.resolve_git(USER, live.task_id, panel)
        self.assertEqual(resolve.call_count, 1)
        self.assertEqual((out["git"]["project"], out["git"]["commit_short"]), ("proj", "aaaaaaaa"))
        from src.service.tasks import TaskError
        with self.assertRaises(TaskError):
            self.manager.resolve_git("user-two", live.task_id, panel)

    def test_ordinary_views_are_a_nameless_hint_even_after_resolving(self) -> None:
        self.child_behavior = "slow"
        live = self.start()
        self.addCleanup(lambda: (self.release_child.set(), base.until(lambda: live.done.is_set())))
        self.manager._observe(USER, live.task_id, "box", "proj")
        answers = {"state": "ok", "project": "proj", "branch": "main", "worktree": None, "commit": "a" * 40, "resolved_at": "t"}
        with patch("src.service.task_git.resolve_folder", return_value=answers):
            self.manager.resolve_git(USER, live.task_id, Mock())
        hint = {"state": "pending", "origin": "observed", "extra_folders": [], "pending": True, "folders": 1, "rev": 0}
        self.assertEqual(self.service.get_task(USER, live.task_id)["git"], hint)
        self.assertEqual(self.service.list_tasks(USER, None)["tasks"][0]["git"], hint)

    def test_a_refusal_of_one_session_is_neither_stored_nor_shown_to_another(self) -> None:
        self.child_behavior = "slow"
        live = self.start()
        self.addCleanup(lambda: (self.release_child.set(), base.until(lambda: live.done.is_set())))
        self.manager._observe(USER, live.task_id, "box", "proj")
        from src.service.files import FileError
        denied = Mock()
        denied.backend_session.side_effect = FileError(403, "no grant")
        self.assertEqual(self.manager.resolve_git(USER, live.task_id, denied)["git"]["state"], "no_access")
        self.assertNotIn("git", self.record(live.task_id)["observed"][0])
        answers = {"state": "ok", "project": "proj", "branch": "main", "worktree": None, "commit": "a" * 40, "resolved_at": "t"}
        with patch("src.service.task_git.resolve_folder", return_value=answers):
            other = self.manager.resolve_git(USER, live.task_id, Mock())
        self.assertEqual(other["git"]["project"], "proj")
        with patch("src.service.git_projects._scope"):
            self.assertEqual(self.manager.resolve_git(USER, live.task_id, Mock())["git"]["project"], "proj")
        self.assertEqual(self.manager.resolve_git(USER, live.task_id, denied)["git"]["state"], "no_access")
        self.assertEqual(self.record(live.task_id)["observed"][0]["git"]["state"], "ok")


class GitRouteTests(base.AsyncFixture):
    def test_the_route_resolves_under_the_parent_agent_and_needs_a_session(self) -> None:
        from fastapi.testclient import TestClient
        from src.web.app import create_app
        from tests.support.auth_helpers import login

        self.child_behavior = "slow"
        live = self.start()
        self.addCleanup(lambda: (self.release_child.set(), base.until(lambda: live.done.is_set())))
        self.manager._observe(USER, live.task_id, "box", "proj")
        anonymous = TestClient(create_app(self.service))
        self.assertEqual(anonymous.get(f"/api/tasks/{live.task_id}/git").status_code, 401)
        with TestClient(create_app(self.service)) as client:
            login(client, USER)
            calls = []
            git = {"state": "not_git", "resolved_at": "t"}
            with patch("src.web.files_api.load_panel", side_effect=lambda *a: calls.append(a[1]) or Mock()), \
                    patch("src.service.task_git.resolve_folder", return_value=git):
                body = client.get(f"/api/tasks/{live.task_id}/git").json()
            self.assertEqual(calls, [base.AGENT])
            self.assertEqual(body["git"]["state"], "not_git")

    def test_a_failed_read_answers_with_its_status_and_caches_nothing(self) -> None:
        from fastapi.testclient import TestClient
        from src.service.files import FileError
        from src.web.app import create_app
        from tests.support.auth_helpers import login

        self.child_behavior = "slow"
        live = self.start()
        self.addCleanup(lambda: (self.release_child.set(), base.until(lambda: live.done.is_set())))
        self.manager._observe(USER, live.task_id, "box", "proj")
        with TestClient(create_app(self.service)) as client:
            login(client, USER)
            with patch("src.web.files_api.load_panel", return_value=Mock()), \
                    patch("src.service.task_git.resolve_folder", side_effect=FileError(504, "timed out")):
                reply = client.get(f"/api/tasks/{live.task_id}/git")
        self.assertEqual(reply.status_code, 504)
        self.assertNotIn("git", self.record(live.task_id)["observed"][0])

    def test_a_new_folder_after_a_resolved_one_is_resolved_alone(self) -> None:
        self.child_behavior = "slow"
        live = self.start()
        self.addCleanup(lambda: (self.release_child.set(), base.until(lambda: live.done.is_set())))
        self.manager._observe(USER, live.task_id, "box", "old")
        refused = {"state": "not_git", "resolved_at": "t"}
        with patch("src.service.task_git.resolve_folder", return_value=refused) as resolve:
            self.manager.resolve_git(USER, live.task_id, Mock())
            self.manager._observe(USER, live.task_id, "box", "new")
            first = self.manager.resolve_git(USER, live.task_id, Mock())
        self.assertEqual([c.args[2] for c in resolve.call_args_list], ["old", "new"])
        self.assertEqual((first["git"]["state"], first["git"]["pending"]), ("not_git", False))


class SignalObservedTests(ObservedFolderTests):
    def sig(self, folder: str, kind: str) -> None:
        self.manager._observe(USER, self.live.task_id, "box", folder, kind)

    def rev(self) -> int:
        return int(self.record(self.live.task_id).get("observed_rev") or 0)

    def test_a_signal_is_written_at_once_when_it_moves_folder_and_bumps_the_revision(self) -> None:
        self.see("a")
        base = self.rev()
        self.sig("a", "edit")
        first = self.rev()
        self.sig("a", "edit")  # same folder: held for the next flush, no write
        self.assertEqual(self.rev(), first)
        self.sig("b", "edit")  # another folder: written now
        entries = {e["folder"]: e for e in self.observed()}
        self.assertIn("edit_ts", entries["b"])
        self.assertGreater(self.rev(), first)
        self.assertGreater(first, base)

    def test_a_signal_does_not_count_as_a_call_and_old_records_stay_valid(self) -> None:
        self.see("a", times=2)
        self.sig("a", "cwd")
        self.assertEqual(self.observed()[0]["count"], 2)
        record = self.record(self.live.task_id)
        record.pop("observed_rev", None)
        self.assertEqual(self.manager.view(record)["git"]["rev"], 0)

    def test_the_same_folder_signal_after_the_interval_is_flushed_without_a_revision_change(self) -> None:
        self.sig("a", "edit")
        before = self.rev()
        self.sig("a", "edit")
        with patch("src.service.tasks.monotonic", lambda: self.live_seen_time() + OBSERVE_FLUSH_SECONDS + 1):
            self.sig("a", "edit")
        self.assertEqual(self.rev(), before)
