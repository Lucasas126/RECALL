"""Read-only Git project discovery on a terminal backend: HEAD, local branches, linked worktrees, access boundaries."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from src.service.files import FileError, FileGrants, FilePanel
from src.service.git_projects import discover
from src.terminal.backends import Result
from tests.files.test_file_panel_api import AGENT, PanelFixture

GIT = shutil.which("git")
ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, **ENV}
    return subprocess.run([GIT, *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


class ShellBackend:
    """Runs the script with bash in the given folder, like a real backend (optionally with a restricted PATH)."""

    def __init__(self, path: str | None = None):
        self.path = path

    def run(self, command, cwd, timeout, stdin=None):
        env = {**os.environ, **ENV}
        if self.path is not None:
            env["PATH"] = self.path
        done = subprocess.run(["/bin/bash", "-c", command], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
        return Result(done.returncode, done.stdout, done.stderr)


class Session:
    def __init__(self, workdir: Path, audit: Path, backend: ShellBackend | None = None):
        self.name, self.user_id, self.agent_id = "atlas", "user-a", AGENT
        self.audit_file, self.workdir, self.local = audit, str(workdir), False
        self.backend = backend or ShellBackend()
        self.rules = None

    def protected(self):
        return self.rules

    def local_cwd(self, cwd=None):
        return self.workdir


@unittest.skipUnless(GIT, "git is not installed")
class DiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.session = Session(self.work, self.audit)
        self.panel = FilePanel("user-a", AGENT, Mock(names=lambda: []), {"atlas": self.session}, FileGrants(), "sid")
        self.panel.grant("atlas")

    def repo(self, name: str = "proj", commit: bool = True) -> Path:
        path = self.work / name
        path.mkdir()
        git(path, "init", "-q", "-b", "main")
        if commit:
            (path / "a.txt").write_text("a", encoding="utf-8")
            git(path, "add", ".")
            git(path, "commit", "-q", "-m", "first")
        return path

    def find(self, path: str = "proj") -> dict:
        return discover(self.panel, "backend:atlas", path)

    def refused(self, path: str = "proj") -> FileError:
        with self.assertRaises(FileError) as caught:
            self.find(path)
        return caught.exception

    # ------------------------------------------------------------------ happy paths
    def test_branch_head_and_local_branches(self) -> None:
        repo = self.repo()
        git(repo, "branch", "feature/x")
        body = self.find()
        sha = git(repo, "rev-parse", "HEAD")
        self.assertEqual(body["head"], {"state": "branch", "branch": "main", "commit": sha})
        self.assertEqual([b["name"] for b in body["branches"]], ["feature/x", "main"])
        self.assertEqual([b["name"] for b in body["branches"] if b["current"]], ["main"])
        self.assertEqual(body["worktrees"], [{"path": "proj", "head": sha, "branch": "main", "state": "branch", "current": True,
                                              "locked": False, "prunable": False}])
        self.assertEqual(body["hidden_worktrees"], 0)
        self.assertEqual((body["root"], body["path"], body["truncated"]), ("backend:atlas", "proj", False))
        self.assertIn("file_panel_git_project", self.audit.read_text(encoding="utf-8"))

    def test_unborn_head(self) -> None:
        self.repo(commit=False)
        body = self.find()
        self.assertEqual(body["head"], {"state": "unborn", "branch": "main", "commit": None})
        self.assertEqual(body["branches"], [])
        self.assertEqual(body["worktrees"][0]["state"], "unborn")

    def test_detached_head(self) -> None:
        repo = self.repo()
        sha = git(repo, "rev-parse", "HEAD")
        git(repo, "checkout", "-q", "--detach")
        body = self.find()
        self.assertEqual(body["head"], {"state": "detached", "branch": None, "commit": sha})
        self.assertEqual([b["current"] for b in body["branches"]], [False])
        self.assertEqual(body["worktrees"][0]["state"], "detached")

    def test_linked_worktrees_inside_the_folder(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt-topic"))
        sha = git(repo, "rev-parse", "HEAD")
        git(repo, "worktree", "add", "-q", "--detach", str(self.work / "wt-detached"), sha)
        body = self.find()
        by_path = {w["path"]: w for w in body["worktrees"]}
        self.assertEqual(set(by_path), {"proj", "wt-topic", "wt-detached"})
        self.assertEqual((by_path["wt-topic"]["branch"], by_path["wt-topic"]["state"]), ("topic", "branch"))
        self.assertEqual(by_path["wt-detached"]["state"], "detached")
        self.assertEqual([p for p, w in by_path.items() if w["current"]], ["proj"])
        self.assertEqual({b["name"]: b["worktree"] for b in body["branches"]}, {"main": "proj", "topic": "wt-topic"})
        linked = self.find("wt-topic")  # the linked worktree as the selected project
        self.assertEqual(linked["head"]["branch"], "topic")
        self.assertEqual([w["path"] for w in linked["worktrees"] if w["current"]], ["wt-topic"])

    def test_worktree_outside_the_folder_is_only_counted(self) -> None:
        repo = self.repo()
        outside = self.tmp / "elsewhere-worktree"
        git(repo, "worktree", "add", "-q", "-b", "away", str(outside))
        body = self.find()
        self.assertEqual([w["path"] for w in body["worktrees"]], ["proj"])
        self.assertEqual(body["hidden_worktrees"], 1)
        self.assertNotIn("elsewhere", str(body))
        self.assertIn("away", [b["name"] for b in body["branches"]])
        self.assertIsNone(next(b for b in body["branches"] if b["name"] == "away")["worktree"])

    def test_protected_worktree_is_hidden(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "keep", str(self.work / "vault"))
        self.session.rules = Mock(reason=lambda path, cwd=".": "a secret" if path.endswith("/vault") else None)
        body = self.find()
        self.assertEqual([w["path"] for w in body["worktrees"]], ["proj"])
        self.assertEqual(body["hidden_worktrees"], 1)
        self.assertNotIn("vault", str(body))

    def test_branch_listing_is_bounded(self) -> None:
        repo = self.repo()
        for name in ("b1", "b2", "b3"):
            git(repo, "branch", name)
        with patch("src.service.git_projects.FILE_PANEL", Mock(max_entries=2)):
            body = self.find()
        self.assertEqual(len(body["branches"]), 2)
        self.assertTrue(body["truncated"])

    # ------------------------------------------------------------------ refusals
    def test_not_a_repository(self) -> None:
        (self.work / "plain").mkdir()
        error = self.refused("plain")
        self.assertEqual((error.status, error.body["code"]), (400, "not_git_repository"))

    def test_subfolder_does_not_disclose_the_parent_project(self) -> None:
        repo = self.repo()
        (repo / "sub").mkdir()
        error = self.refused("proj/sub")
        self.assertEqual((error.status, error.body["code"]), (400, "not_project_root"))
        self.assertNotIn(str(self.tmp), str(error.body))

    def test_missing_folder_and_file(self) -> None:
        self.assertEqual(self.refused("nope").status, 404)
        (self.work / "f.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.refused("f.txt").status, 404)

    def test_git_not_installed(self) -> None:
        self.repo()
        self.session.backend = ShellBackend(path="/nonexistent")
        error = self.refused()
        self.assertEqual((error.status, error.body["code"]), (404, "git_unavailable"))

    def test_protected_project_path(self) -> None:
        self.repo()
        self.session.rules = Mock(reason=lambda path, cwd=".": "a secret" if path == "proj" else None)
        self.assertEqual(self.refused().status, 403)

    def test_path_validation(self) -> None:
        for bad in ("../x", "/etc", "~/x", "a\nb"):
            self.assertEqual(self.refused(bad).status, 400, bad)

    def test_separate_git_dir_outside_the_folder(self) -> None:
        outside = self.tmp / "meta"
        subprocess.run([GIT, "init", "-q", "-b", "main", "--separate-git-dir", str(outside), str(self.work / "proj")],
                       check=True, capture_output=True, env={**os.environ, **ENV})
        error = self.refused()
        self.assertEqual((error.status, error.body["code"]), (403, "outside_authorized_folder"))
        self.assertNotIn("meta", str(error.body))

    def test_linked_worktree_with_common_dir_outside_the_folder(self) -> None:
        main = self.tmp / "main-repo"
        main.mkdir()
        git(main, "init", "-q", "-b", "main")
        (main / "a.txt").write_text("a", encoding="utf-8")
        git(main, "add", ".")
        git(main, "commit", "-q", "-m", "first")
        git(main, "worktree", "add", "-q", "-b", "side", str(self.work / "linked"))
        error = self.refused("linked")
        self.assertEqual((error.status, error.body["code"]), (403, "outside_authorized_folder"))
        self.assertNotIn("main-repo", str(error.body))

    def test_symlink_leaving_the_folder(self) -> None:
        repo = self.tmp / "real-proj"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        os.symlink(repo, self.work / "link")
        self.assertEqual(self.refused("link").status, 403)

    # ------------------------------------------------------------------ hostile input
    def test_hostile_names_and_config_do_not_execute(self) -> None:
        marker = self.tmp / "marker"
        repo = self.repo("it's $(touch hostile) `touch hostile`")
        hook = self.tmp / "hook.sh"
        hook.write_text(f"#!/bin/sh\ntouch '{marker}'\n", encoding="utf-8")
        hook.chmod(0o755)
        for key in ("core.fsmonitor", "core.pager", "core.sshCommand", "core.hooksPath", "core.editor"):
            git(repo, "config", key, str(hook))
        git(repo, "config", "alias.branch", f"!{hook}")
        body = self.find("it's $(touch hostile) `touch hostile`")
        self.assertEqual(body["head"]["branch"], "main")
        self.assertFalse(marker.exists())
        self.assertFalse((self.work / "hostile").exists())

    def test_leading_dash_path_is_a_path_not_an_option(self) -> None:
        self.assertEqual(self.refused("-C").status, 404)

    def test_user_git_config_is_ignored(self) -> None:
        repo = self.repo()
        marker = self.tmp / "marker2"
        hook = self.tmp / "hook2.sh"
        hook.write_text(f"#!/bin/sh\ntouch '{marker}'\n", encoding="utf-8")
        hook.chmod(0o755)
        home = self.tmp / "home"
        home.mkdir()
        (home / ".gitconfig").write_text(f"[core]\n\tfsmonitor = {hook}\n[alias]\n\tbranch = !{hook}\n", encoding="utf-8")
        with patch.dict(os.environ, {"HOME": str(home), "XDG_CONFIG_HOME": str(home)}):
            os.environ.pop("GIT_CONFIG_GLOBAL", None)
            with patch.dict(ENV, {"GIT_CONFIG_GLOBAL": str(home / ".gitconfig")}):
                self.assertEqual(self.find()["head"]["branch"], "main")
        self.assertFalse(marker.exists())
        self.assertTrue(repo.exists())


class AccessTests(PanelFixture):
    """The route goes through the same grants and audit as the rest of the file panel."""

    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        (self.work / "plain").mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.sessions["user-a"] = {"atlas": Session(self.work, self.audit)}

    def project(self, **params):
        return self.client.get("/api/files/git/project", params={"agent": AGENT, "root": "backend:atlas", "path": "plain", **params})

    def test_needs_the_backend_grant(self) -> None:
        denied = self.project()
        self.assertEqual((denied.status_code, denied.json()), (403, {"error": "approval_required", "backend": "atlas"}))
        self.assertFalse(self.audit.exists())

    def test_error_body_and_audit_after_grant(self) -> None:
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})
        response = self.project()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "not_git_repository")
        self.assertIn("file_panel_git_project", self.audit.read_text(encoding="utf-8"))

    def test_sources_and_unknown_roots_are_refused(self) -> None:
        self.assertEqual(self.project(root="notes").status_code, 400)
        self.assertEqual(self.project(root="backend:ghost").status_code, 404)

    def test_grant_is_per_backend_not_widened(self) -> None:
        self.sessions["user-a"]["other"] = Session(self.work, self.audit)
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})
        self.assertEqual(self.project(root="backend:other").status_code, 403)

    def test_other_users_agent_is_unknown(self) -> None:
        from fastapi.testclient import TestClient
        from tests.support.auth_helpers import login

        other = TestClient(self.app)
        other.__enter__()
        self.addCleanup(other.__exit__, None, None, None)
        login(other, "user-b")
        self.assertEqual(other.get("/api/files/git/project", params={"agent": AGENT, "root": "backend:atlas"}).status_code, 404)

    def test_login_required(self) -> None:
        from fastapi.testclient import TestClient

        self.assertEqual(TestClient(self.app).get("/api/files/git/project", params={"agent": AGENT}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
