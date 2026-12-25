"""Fixed comparison base resolution script (synthetic repositories only, no diff, no service)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.service import git_project_scripts as scripts

GIT = shutil.which("git")
ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def git(cwd, *args):
    return subprocess.run([GIT, *args], cwd=cwd, env={**os.environ, **ENV}, check=True, capture_output=True, text=True).stdout.strip()


def parse(stdout: str) -> dict[str, str]:
    lines = stdout.split("\n")
    assert lines[0] == "@COMPARE 1" and lines[-2] == "@END" and lines[-1] == "", lines
    return dict(line[1:].split(" ", 1) for line in lines[1:-2])


@unittest.skipUnless(GIT, "git not installed")
class CompareBaseScriptTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.root = self.base / "proj"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        self.commit("a")
        self.gitdir = self.common = self.root / ".git"

    def commit(self, name):
        (self.root / f"{name}.txt").write_text(name)
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", name)
        return git(self.root, "rev-parse", "HEAD")

    def run_script(self, ref="main", path=None):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              ref=ref) + scripts.COMPARE_BASE
        env = {"PATH": path or os.environ["PATH"], "HOME": str(self.base)}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def fails(self, code, **kw):
        r = self.run_script(**kw)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)

    def test_feature_branch_resolves_fork_point_with_full_oids(self):
        fork = git(self.root, "rev-parse", "HEAD")
        git(self.root, "switch", "-q", "-c", "feat")
        head = self.commit("b")
        git(self.root, "switch", "-q", "main")
        main = self.commit("c")
        git(self.root, "switch", "-q", "feat")
        (self.root / "dirty.txt").write_text("working change")
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(parse(r.stdout), {"REF": "refs/heads/main", "REFOID": main, "HEADOID": head, "BASEOID": fork, "DETACHED": "0"})

    def test_reference_equal_to_head_and_ancestor(self):
        head = git(self.root, "rev-parse", "HEAD")
        got = parse(self.run_script().stdout)
        self.assertEqual((got["REFOID"], got["HEADOID"], got["BASEOID"]), (head, head, head))
        git(self.root, "branch", "old")
        new = self.commit("b")
        got = parse(self.run_script(ref="old").stdout)
        self.assertEqual((got["REFOID"], got["HEADOID"], got["BASEOID"]), (head, new, head))

    def test_detached_head(self):
        head = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "--detach")
        self.commit("b")
        got = parse(self.run_script().stdout)
        self.assertEqual((got["DETACHED"], got["BASEOID"]), ("1", head))

    def test_oids_are_sha256_when_the_repository_is(self):
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        head = self.commit("x")
        self.assertEqual(len(head), 64)
        self.assertEqual(parse(self.run_script().stdout)["BASEOID"], head)

    def test_invalid_reference_names(self):
        for ref in ("", "-x", "--all", "/main", "main/", "a..b", "a b", "main^", "main~1", "HEAD", "@{u}", "x\ny", "a:b", "x.lock",
                    "$(touch bad)", "a;b", "a//b", "ma*"):
            with self.subTest(ref=ref):
                self.fails(14, ref=ref) if ref != "HEAD" else self.fails(15, ref=ref)

    def test_missing_reference_and_non_branch_refs(self):
        self.fails(15, ref="nope")
        git(self.root, "tag", "v1")
        self.fails(15, ref="v1")
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.fails(15, ref="origin/main")

    def test_unborn_head(self):
        other = self.base / "empty"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        self.fails(16)

    def test_branch_pointing_at_a_non_commit_is_an_error(self):
        blob = subprocess.run([GIT, "hash-object", "-w", "--stdin"], cwd=self.root, input="x", env={**os.environ, **ENV},
                              capture_output=True, text=True, check=True).stdout.strip()
        (self.gitdir / "refs" / "heads" / "blob").write_text(blob + "\n")
        self.fails(11, ref="blob")

    def test_shallow_repository_is_refused(self):
        (self.common / "shallow").write_text(git(self.root, "rev-parse", "HEAD") + "\n")
        self.fails(17)

    def test_unrelated_histories(self):
        git(self.root, "switch", "-q", "--orphan", "other")
        self.commit("z")
        self.fails(18)

    def test_ambiguous_criss_cross_history(self):
        git(self.root, "switch", "-q", "-c", "p")
        self.commit("p1")
        git(self.root, "switch", "-q", "-c", "q", "main")
        self.commit("q1")
        git(self.root, "switch", "-q", "-c", "pm", "p")
        git(self.root, "merge", "-q", "--no-edit", "q")
        git(self.root, "switch", "-q", "-c", "qm", "q")
        git(self.root, "merge", "-q", "--no-edit", "p")
        self.assertEqual(len(git(self.root, "merge-base", "--all", "pm", "qm").split("\n")), 2)
        self.fails(19, ref="pm")

    def test_partial_clone_is_refused(self):
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n[remote \"origin\"]\n\tpromisor = true\n")
        self.fails(13)

    def test_unsafe_config_is_refused_and_nothing_runs(self):
        marker = self.base / "marker"
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + f"[core]\n\tfsmonitor = touch {marker}\n")
        self.fails(9)
        self.assertFalse(marker.exists())

    def test_hostile_environment_is_ignored(self):
        marker = self.base / "marker"
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              ref="main") + scripts.COMPARE_BASE
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base), "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor",
               "GIT_CONFIG_VALUE_0": f"touch {marker}", "GIT_EXTERNAL_DIFF": f"touch {marker}"}
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(marker.exists())

    def test_writes_nothing(self):
        before = subprocess.run(["find", str(self.gitdir), "-type", "f", "-newer", str(self.gitdir / "HEAD")],
                                capture_output=True, text=True).stdout
        index = (self.gitdir / "index").read_bytes()
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual((self.gitdir / "index").read_bytes(), index)
        self.assertFalse((self.gitdir / "index.lock").exists())
        self.assertEqual(before, subprocess.run(["find", str(self.gitdir), "-type", "f", "-newer", str(self.gitdir / "HEAD")],
                                                capture_output=True, text=True).stdout)

    def test_linked_worktree(self):
        fork = git(self.root, "rev-parse", "HEAD")
        wt = self.base / "wt"
        git(self.root, "worktree", "add", "-q", "-b", "side", str(wt))
        self.root, self.gitdir = wt, self.common / "worktrees" / "wt"
        head = self.commit("w")
        got = parse(self.run_script().stdout)
        self.assertEqual((got["HEADOID"], got["BASEOID"], got["DETACHED"]), (head, fork, "0"))

    def test_git_failure_is_an_error(self):
        (self.gitdir / "refs" / "heads" / "main").write_text("0" * 40 + "\n")
        self.assertNotEqual(self.run_script().returncode, 0)

    def test_script_has_no_network_or_write_commands(self):
        text = scripts.COMPARE_BASE
        for word in ("fetch", "pull", "push", "git clone", "update-ref", "gc ", "checkout", "git diff", "rev-list", "ls-remote"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
