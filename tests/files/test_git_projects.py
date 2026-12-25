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
                                              "locked": False}])
        self.assertEqual(body["hidden_worktrees"], 0)
        self.assertEqual((body["root"], body["path"], body["truncated"]), ("backend:atlas", "proj", False))
        self.assertIn("file_panel_git_read", self.audit.read_text(encoding="utf-8"))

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

    # ------------------------------------------------------------------ fail closed, checked before Git runs
    def git_calls(self) -> Path:
        """Put a `git` shim first on PATH that records every start; returns the log file."""
        shim = self.tmp / "shim"
        shim.mkdir()
        log = self.tmp / "git-calls"
        script = shim / "git"
        script.write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\nexec '{GIT}' \"$@\"\n", encoding="utf-8")
        script.chmod(0o755)
        self.session.backend = ShellBackend(path=f"{shim}:{os.environ['PATH']}")
        return log

    def test_protected_git_dir_is_refused_before_git_starts(self) -> None:
        self.repo()
        log = self.git_calls()
        self.session.rules = Mock(reason=lambda path, cwd=".": "a secret" if path.endswith("proj/.git") else None)
        error = self.refused()
        self.assertEqual((error.status, error.body["code"]), (403, "protected_path"))
        self.assertFalse(log.exists())

    def test_protected_common_dir_of_a_linked_worktree_is_refused_before_git_starts(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        log = self.git_calls()
        self.session.rules = Mock(reason=lambda path, cwd=".": "a secret" if path.endswith("proj/.git") else None)
        error = self.refused("wt")
        self.assertEqual(error.body["code"], "protected_path")
        self.assertFalse(log.exists())

    def test_protected_worktree_git_dir_is_refused_before_git_starts(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        log = self.git_calls()
        self.session.rules = Mock(reason=lambda path, cwd=".": "a secret" if "/.git/worktrees/" in path else None)
        error = self.refused("wt")
        self.assertEqual(error.body["code"], "protected_path")
        self.assertFalse(log.exists())

    def test_git_runs_only_after_every_check(self) -> None:
        self.repo()
        log = self.git_calls()
        self.find()
        self.assertTrue(log.exists())
        for call in log.read_text(encoding="utf-8").splitlines():
            self.assertTrue(call.split()[0:1] != ["rev-parse"] or "--git-dir" not in call, call)

    def test_symlinked_git_entry_is_unsupported(self) -> None:
        repo = self.repo()
        shutil.move(repo / ".git", self.work / "real-git")
        os.symlink(self.work / "real-git", repo / ".git")
        self.assertEqual(self.refused().body["code"], "unsupported_layout")

    def test_malformed_gitfile_is_unsupported(self) -> None:
        repo = self.work / "proj"
        repo.mkdir()
        for text in ("nonsense\n", "gitdir: \n", "gitdir: /nonexistent\n", "gitdir: a\ngitdir: b\n"):
            (repo / ".git").write_text(text, encoding="utf-8")
            self.assertEqual(self.refused().body["code"], "unsupported_layout", text)

    def test_object_alternates_are_unsupported(self) -> None:
        repo = self.repo()
        (repo / ".git" / "objects" / "info").mkdir(parents=True, exist_ok=True)
        (repo / ".git" / "objects" / "info" / "alternates").write_text("/elsewhere/objects\n", encoding="utf-8")
        self.assertEqual(self.refused().body["code"], "unsupported_layout")

    def test_gitfile_pointing_at_a_foreign_repository_is_refused(self) -> None:
        other = self.tmp / "foreign"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        project = self.work / "proj"
        project.mkdir()
        (project / ".git").write_text(f"gitdir: {other / '.git'}\n", encoding="utf-8")
        error = self.refused()
        self.assertEqual(error.body["code"], "outside_authorized_folder")
        self.assertNotIn("foreign", str(error.body))

    def test_gitfile_to_a_non_worktree_gitdir_inside_is_unsupported(self) -> None:
        repo = self.repo("main-repo")
        project = self.work / "proj"
        project.mkdir()
        (project / ".git").write_text(f"gitdir: {repo / '.git'}\n", encoding="utf-8")
        git(repo, "config", "extensions.worktreeConfig", "false")
        body = self.find()  # a gitfile naming a plain repository is not a linked worktree: it must not claim it
        self.assertEqual([w["current"] for w in body["worktrees"]].count(True), 0)

    def test_forged_worktree_records_are_ignored_or_refused(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        entry = next((repo / ".git" / "worktrees").iterdir())
        (entry / "gitdir").write_text("relative/.git\n", encoding="utf-8")
        self.assertEqual(self.refused().body["code"], "unsupported_layout")
        (entry / "gitdir").write_text(f"{self.work / 'wt' / '.git'}\n", encoding="utf-8")
        (entry / "HEAD").write_text("garbage\n", encoding="utf-8")
        self.assertEqual(self.refused().body["code"], "unsupported_layout")

    def test_worktree_record_with_a_missing_folder_is_only_counted(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        shutil.rmtree(self.work / "wt")
        body = self.find()
        self.assertEqual([w["path"] for w in body["worktrees"]], ["proj"])
        self.assertEqual(body["hidden_worktrees"], 1)

    def test_linked_worktree_whose_back_link_does_not_match_is_refused(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        other = self.work / "wt2"
        shutil.copytree(self.work / "wt", other, symlinks=True)  # a copy that claims the same worktree record
        self.assertEqual(self.refused("wt2").body["code"], "unsupported_layout")

    def test_control_characters_in_a_folder_name_are_refused(self) -> None:
        self.repo("new\x01line")
        self.assertEqual(self.refused("new\x01line").body["code"], "unsupported_layout")

    def test_template_markers_in_the_folder_name_are_data(self) -> None:
        self.repo("__LIMIT__")
        self.assertEqual(self.find("__LIMIT__")["head"]["branch"], "main")
        self.repo("x$(limit)")
        self.assertEqual(self.find("x$(limit)")["head"]["branch"], "main")

    def test_worktree_scan_is_bounded_at_the_source(self) -> None:
        repo = self.repo()
        for i in range(4):
            git(repo, "worktree", "add", "-q", "--detach", str(self.work / f"w{i}"))
        with patch("src.service.git_projects.FILE_PANEL", Mock(max_entries=2)):
            body = self.find()
        self.assertTrue(body["truncated"])
        self.assertLessEqual(len(body["worktrees"]), 2)

    def test_cut_output_is_refused(self) -> None:
        self.repo()
        real = self.session.backend.run

        def cut(*args, **kwargs):
            result = real(*args, **kwargs)
            result.truncated = True
            return result

        self.session.backend.run = cut
        self.assertEqual(self.refused().body["code"], "unsupported_layout")

    def test_unusual_worktree_paths_are_framed_safely_or_refused(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "odd", str(self.work / "a b'\"$x"))
        self.assertIn("a b'\"$x", [w["path"] for w in self.find()["worktrees"]])
        git(repo, "worktree", "add", "-q", "-b", "tabbed", str(self.work / "a\ttab"))  # the record separator: ambiguous
        self.assertEqual(self.refused().body["code"], "unsupported_layout")

    # ------------------------------------------------------------------ review round 3
    def test_scan_terminates_when_the_working_folder_is_the_filesystem_root(self) -> None:
        (self.work / "plain").mkdir()
        self.session.workdir = "/"
        self.session.backend = ShellBackend()
        with patch("src.service.files._TIMEOUT", 8):
            error = self.refused(str(self.work / "plain").lstrip("/"))
        self.assertEqual(error.body["code"], "not_git_repository")

    def test_single_line_files_must_be_one_terminated_regular_line(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        gitfile = self.work / "wt" / ".git"
        good = gitfile.read_text(encoding="utf-8")
        for text in (good + "second", good + "second\n", good.rstrip("\n"), "gitdir: " + "a" * 5000 + "\n"):
            gitfile.write_text(text, encoding="utf-8")
            self.assertEqual(self.refused("wt").body["code"], "unsupported_layout", repr(text[:40]))
        gitfile.write_text(good, encoding="utf-8")
        self.assertEqual(self.find("wt")["head"]["branch"], "topic")
        head = repo / ".git" / "HEAD"
        original = head.read_text(encoding="utf-8")
        for text in (original + "extra", original + "extra\n", original.rstrip("\n")):
            head.write_text(text, encoding="utf-8")
            self.assertEqual(self.refused().body["code"], "unsupported_layout", repr(text))
        head.write_text(original, encoding="utf-8")
        elsewhere = self.work / "head-copy"
        elsewhere.write_text(original, encoding="utf-8")
        head.unlink()
        os.symlink(elsewhere, head)
        self.assertEqual(self.refused().body["code"], "unsupported_layout")

    def test_listed_worktrees_need_a_matching_reverse_link(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "a", str(self.work / "wa"))
        git(repo, "worktree", "add", "-q", "-b", "b", str(self.work / "wb"))
        git(repo, "worktree", "add", "-q", "-b", "c", str(self.work / "wc"))
        (self.work / "wa" / ".git").write_text(f"gitdir: {self.work / 'wb' / '.git'}\n", encoding="utf-8")  # points elsewhere
        (self.work / "wb" / ".git").unlink()  # no link back at all
        (self.work / "wc" / ".git").write_text("garbage\n", encoding="utf-8")
        body = self.find()
        self.assertEqual([w["path"] for w in body["worktrees"]], ["proj"])
        self.assertEqual(body["hidden_worktrees"], 3)
        self.assertEqual({b["worktree"] for b in body["branches"]}, {"proj", None})

    def test_stale_record_naming_an_unrelated_folder_is_not_disclosed(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        (self.work / "unrelated").mkdir()
        entry = next((repo / ".git" / "worktrees").iterdir())
        (entry / "gitdir").write_text(f"{self.work / 'unrelated' / '.git'}\n", encoding="utf-8")
        body = self.find()
        self.assertNotIn("unrelated", str(body))
        self.assertEqual(body["hidden_worktrees"], 1)

    def test_symlinked_worktrees_container_is_unsupported(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        real = self.work / "moved-worktrees"
        shutil.move(repo / ".git" / "worktrees", real)
        os.symlink(real, repo / ".git" / "worktrees")
        self.assertEqual(self.refused().body["code"], "unsupported_layout")
        self.assertEqual(self.refused("wt").body["code"], "unsupported_layout")

    def test_local_config_includes_are_refused(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        config = repo / ".git" / "config"
        original = config.read_text(encoding="utf-8")
        for header in ("[include]\n\tpath = ../extra\n", "[includeIf \"gitdir:/x/\"]\n\tpath = ../extra\n", "[ INCLUDE ]\npath=x\n"):
            config.write_text(original + header, encoding="utf-8")
            self.assertEqual(self.refused().body["code"], "unsupported_layout", header)
            self.assertEqual(self.refused("wt").body["code"], "unsupported_layout", header)
        config.write_text(original, encoding="utf-8")
        (repo / ".git" / "config.worktree").write_text("[include]\npath=x\n", encoding="utf-8")
        self.assertEqual(self.refused().body["code"], "unsupported_layout")
        (repo / ".git" / "config.worktree").unlink()
        self.assertEqual(self.find()["head"]["branch"], "main")

    def test_ordinary_config_is_accepted_and_a_symlinked_config_is_not(self) -> None:
        repo = self.repo()
        git(repo, "config", "user.name", "someone")
        git(repo, "config", "core.filemode", "false")
        self.assertEqual(self.find()["head"]["branch"], "main")
        config = repo / ".git" / "config"
        copy = self.work / "config-copy"
        shutil.copy(config, copy)
        config.unlink()
        os.symlink(copy, config)
        self.assertEqual(self.refused().body["code"], "unsupported_layout")

    # ------------------------------------------------------------------ review round 4: never open unauthorized targets
    def watch(self) -> tuple[Path, list[str]]:
        """A `tail` shim logging the files it reads and a recorder of every script sent to the backend."""
        shim = self.tmp / "tailshim"
        shim.mkdir()
        log = self.tmp / "tail-calls"
        real_tail = shutil.which("tail")
        script = shim / "tail"
        script.write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\nexec '{real_tail}' \"$@\"\n", encoding="utf-8")
        script.chmod(0o755)
        self.session.backend = ShellBackend(path=f"{shim}:{os.environ['PATH']}")
        sent: list[str] = []
        real = self.session.backend.run

        def run(command, *args, **kwargs):
            sent.append(command)
            return real(command, *args, **kwargs)

        self.session.backend.run = run
        return log, sent

    def linked_outside(self) -> Path:
        repo = self.repo()
        outside = self.tmp / "outside-wt"
        git(repo, "worktree", "add", "-q", "-b", "away", str(outside))
        return outside

    def test_outside_worktree_is_never_opened(self) -> None:
        outside = self.linked_outside()
        log, sent = self.watch()
        body = self.find()
        self.assertEqual(body["hidden_worktrees"], 1)
        self.assertNotIn("outside-wt", "".join(sent[3:]) if len(sent) > 3 else "")
        self.assertFalse(log.exists() and str(outside) in log.read_text(encoding="utf-8"))
        self.assertFalse(any(str(outside) in command for command in sent[1:]))

    def test_protected_worktree_is_never_opened(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "keep", str(self.work / "vault"))
        self.session.rules = Mock(reason=lambda path, cwd=".": "a secret" if path.endswith("vault") else None)
        log, sent = self.watch()
        self.assertEqual(self.find()["hidden_worktrees"], 1)
        folder = str(self.work / "vault")
        self.assertFalse(log.exists() and folder in log.read_text(encoding="utf-8"))
        self.assertFalse(any(folder in command for command in sent[1:]))  # no later stage names it

    def test_symlinked_worktree_path_is_hidden_not_followed(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        entry = next((repo / ".git" / "worktrees").iterdir())
        os.symlink(self.work / "wt", self.work / "alias")
        (entry / "gitdir").write_text(f"{self.work / 'alias' / '.git'}\n", encoding="utf-8")
        body = self.find()
        self.assertEqual(body["hidden_worktrees"], 1)
        self.assertEqual([w["path"] for w in body["worktrees"]], ["proj"])

    def test_non_normalized_record_path_is_hidden(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        entry = next((repo / ".git" / "worktrees").iterdir())
        (entry / "gitdir").write_text(f"{self.work}/x/../wt/.git\n", encoding="utf-8")
        body = self.find()
        self.assertEqual((body["hidden_worktrees"], len(body["worktrees"])), (1, 1))

    def test_a_failing_grep_is_not_treated_as_clean(self) -> None:
        self.repo()
        shim = self.tmp / "grepshim"
        shim.mkdir()
        script = shim / "grep"
        script.write_text("#!/bin/sh\nexit 2\n", encoding="utf-8")
        script.chmod(0o755)
        self.session.backend = ShellBackend(path=f"{shim}:{os.environ['PATH']}")
        self.assertEqual(self.refused().body["code"], "unsupported_layout")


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
        self.assertIn("file_panel_git_root", self.audit.read_text(encoding="utf-8"))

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
