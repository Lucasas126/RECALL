"""Commit detail script: metadata plus the diff against a chosen parent (synthetic repositories only, no service)."""
import base64
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.service import git_project_scripts as scripts
from src.service.git_compare import CompareHeader, parse_compare
from src.service.git_history import HistoryHeader, parse_history

GIT = shutil.which("git")
ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Author One",
    "GIT_AUTHOR_EMAIL": "author@example.invalid", "GIT_COMMITTER_NAME": "Committer", "GIT_COMMITTER_EMAIL": "c@example.invalid",
    "GIT_AUTHOR_DATE": "1700000000 +0000", "GIT_COMMITTER_DATE": "1700000000 +0000",
}
LIMIT = 192 * 1024


def git(cwd, *args, env=None):
    return subprocess.run([GIT, *args], cwd=cwd, env={**os.environ, **ENV, **(env or {})}, check=True, capture_output=True,
                          text=True).stdout.strip()


def unframe(stdout: str) -> dict:
    lines = stdout.split("\n")
    assert lines[0] == "@COMMIT 1" and lines[-1] == "" and lines[-2] == "@END" and lines[-4] == "@DATA", lines
    head = {}
    for line in lines[1:-4]:
        key, _, value = line[1:].partition(" ")
        head[key] = value
    head["RAW"] = base64.b64decode(lines[-3], validate=True)
    assert len(head["RAW"]) == int(head.pop("BYTES"))
    return head


@unittest.skipUnless(GIT, "git not installed")
class CommitDiffScriptTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.root = self.base / "proj"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        self.gitdir = self.common = self.root / ".git"
        self.n = 0

    def commit(self, message=None, name=None):
        self.n += 1
        (self.root / (name or f"f{self.n}.txt")).write_text(f"{self.n}\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", message or f"c{self.n}")
        return git(self.root, "rev-parse", "HEAD")

    def merge_repo(self):
        """root, then `side` (adds side.txt) and `main` (adds main.txt) merged: returns (root, side, main, merge)."""
        root = self.commit("root")
        git(self.root, "switch", "-q", "-c", "side")
        side = self.commit("side", name="side.txt")
        git(self.root, "switch", "-q", "main")
        main = self.commit("main", name="main.txt")
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        return root, side, main, git(self.root, "rev-parse", "HEAD")

    def run_script(self, commit, parent="", limit=LIMIT):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              commit=commit, parent=parent, limit=limit) + scripts.COMMIT_DIFF
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base)}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def ok(self, commit, parent="", **kw):
        r = self.run_script(commit, parent, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = unframe(r.stdout)
        meta = base64.b64decode(got["META"], validate=True)
        header = HistoryHeader(got["HEADOID"], got["COMMITOID"], 0, got["DETACHED"] == "1")
        commit_meta = parse_history(meta, header, 1).commits[0]
        cheader = CompareHeader("x", got["COMMITOID"], got["HEADOID"], got["BASEOID"], got["DETACHED"] == "1")
        files = parse_compare(got["RAW"], cheader).files
        return got, commit_meta, {f.path: f.status for f in files}

    def fails(self, code, commit, parent="", **kw):
        r = self.run_script(commit, parent, **kw)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)

    def test_normal_commit_defaults_to_its_only_parent(self):
        first = self.commit("one")
        second = self.commit("two\n\nbody-marker")
        got, meta, files = self.ok(second)
        self.assertEqual((got["PARENTS"], got["PARENT"], got["BASEOID"], got["COMMITOID"]), (first, "1", first, second))
        self.assertEqual((meta.oid, meta.parents, meta.subject, meta.author), (second, (first,), "two", "Author One"))
        self.assertEqual(files, {"f2.txt": "added"})
        self.assertNotIn("body-marker", base64.b64decode(got["META"]).decode())
        self.assertNotIn(b"example.invalid", got["RAW"] + base64.b64decode(got["META"]))

    def test_merge_defaults_to_first_parent_and_any_actual_parent_can_be_chosen(self):
        root, side, main, merge = self.merge_repo()
        got, meta, files = self.ok(merge)
        self.assertEqual((got["PARENTS"], got["PARENT"], got["BASEOID"]), (f"{main} {side}", "1", main))
        self.assertEqual((meta.parents, files), ((main, side), {"side.txt": "added"}))
        self.assertEqual(self.ok(merge, "1")[2], {"side.txt": "added"})
        got2, _, files2 = self.ok(merge, "2")
        self.assertEqual((got2["PARENT"], got2["BASEOID"], files2), ("2", side, {"main.txt": "added"}))

    def test_root_commit_uses_the_empty_tree_and_takes_no_selector(self):
        root = self.commit("root")
        got, meta, files = self.ok(root)
        self.assertEqual((got["PARENTS"], got["PARENT"], meta.parents, files), ("", "", (), {"f1.txt": "added"}))
        self.assertEqual(got["BASEOID"], git(self.root, "hash-object", "-t", "tree", "/dev/null"))
        self.fails(22, root, "1")

    def test_invalid_parent_selectors(self):
        _, _, _, merge = self.merge_repo()
        marker = self.base / "marker"
        for parent in ("0", "3", "01", "1x", "-1", "+1", "1 2", "1.0", "9999", "x", f"$(touch {marker})", "1;touch x", "\u0661", "1\n"):
            with self.subTest(parent=parent):
                self.fails(22, merge, parent)
        self.assertFalse(marker.exists())

    def test_a_parent_object_id_is_not_a_selector(self):
        root, side, main, merge = self.merge_repo()
        self.fails(22, merge, side)

    def test_commit_must_be_a_full_id_of_the_repository_width(self):
        head = self.commit()
        marker = self.base / "marker"
        for bad in ("", "HEAD", "main", "HEAD~1", head[:12], head.upper(), "a" * 64, "a" * 39, f"$(touch {marker})", "--all",
                    f"{head}^{{commit}}", head + "\n"):
            with self.subTest(commit=bad):
                self.fails(20, bad)
        self.assertFalse(marker.exists())

    def test_unreachable_or_non_commit_objects_are_refused(self):
        self.commit("a")
        git(self.root, "switch", "-q", "-c", "other")
        stray = self.commit("stray")
        git(self.root, "switch", "-q", "main")
        git(self.root, "branch", "-q", "-D", "other")
        self.fails(21, stray)
        self.fails(21, git(self.root, "rev-parse", "HEAD^{tree}"))
        self.fails(21, "0" * 40)
        self.fails(21, "1" * 40)
        git(self.root, "tag", "-a", "-m", "t", "v1")
        self.fails(21, git(self.root, "rev-parse", "v1"))

    def test_head_itself_and_ancestors_are_reachable_but_a_rewound_head_hides_the_old_tip(self):
        a = self.commit()
        b = self.commit()
        self.ok(b)
        git(self.root, "reset", "-q", "--hard", a)
        self.fails(21, b)
        self.ok(a)

    def test_detached_and_unborn(self):
        self.fails(16, "a" * 40)
        a = self.commit()
        git(self.root, "checkout", "-q", "--detach")
        b = self.commit()
        got, _, _ = self.ok(a)
        self.assertEqual(got["DETACHED"], "1")
        self.ok(b)

    def test_sha256_repository_and_width_mismatch(self):
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        oid = self.commit()
        got, _, files = self.ok(oid)
        self.assertEqual((len(got["BASEOID"]), files), (64, {"f1.txt": "added"}))
        self.fails(20, "a" * 40)

    def test_overflow_and_bad_limit(self):
        self.commit()
        head = git(self.root, "rev-parse", "HEAD")
        self.fails(12, head, limit=20)
        self.fails(9, head, limit="")
        self.fails(9, head, limit="1;x")

    def test_huge_subject_is_bounded(self):
        head = self.commit("x" * 40000)
        self.fails(12, head)

    def test_rename_and_unicode_path_and_no_content_or_patch(self):
        self.commit("a", name="old.txt")
        (self.root / "old.txt").rename(self.root / "caf\u00e9.txt")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "rename")
        head = git(self.root, "rev-parse", "HEAD")
        got, _, files = self.ok(head)
        self.assertEqual(files, {"caf\u00e9.txt": "renamed"})
        self.assertNotIn(b"@@", got["RAW"])

    def test_no_writes_and_hostile_environment_ignored(self):
        _, _, _, merge = self.merge_repo()
        marker = self.base / "marker"
        hook = self.gitdir / "hooks" / "post-checkout"
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        objects = sorted(str(p) for p in (self.gitdir / "objects").rglob("*"))
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              commit=merge, parent="2", limit=LIMIT) + scripts.COMMIT_DIFF
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base), "GIT_EXTERNAL_DIFF": f"touch {marker}", "GIT_DIR": str(self.base / "no"),
               "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.pager", "GIT_CONFIG_VALUE_0": f"touch {marker}"}
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(marker.exists())
        self.assertEqual(objects, sorted(str(p) for p in (self.gitdir / "objects").rglob("*")))
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})

    def test_root_commit_empty_tree_is_not_written_in_a_fresh_object_store(self):
        root = self.commit()
        empty = git(self.root, "hash-object", "-t", "tree", "/dev/null")
        before = subprocess.run([GIT, "cat-file", "-e", empty], cwd=self.root, env={**os.environ, **ENV}).returncode
        self.ok(root)
        after = subprocess.run([GIT, "cat-file", "-e", empty], cwd=self.root, env={**os.environ, **ENV}).returncode
        self.assertEqual(before, after)

    def test_unsafe_config_partial_clone_and_shallow(self):
        head = self.commit()
        marker = self.base / "marker"
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        cfg.write_text(original + f"[core]\n\tfsmonitor = touch {marker}\n")
        self.fails(9, head)
        self.assertFalse(marker.exists())
        cfg.write_text(original + "[extensions]\n\tpartialclone = origin\n")
        self.fails(13, head)
        cfg.write_text(original)
        (self.common / "shallow").write_text(head + "\n")
        self.fails(17, head)


if __name__ == "__main__":
    unittest.main()
