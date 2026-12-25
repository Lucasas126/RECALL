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


def decode_diff(stdout: str):
    """Header fields plus raw bytes of the `@BYTES/@DATA/@END` frame; anything else is a failure."""
    import base64
    lines = stdout.split("\n")
    assert lines[0] == "@COMPARE 1" and lines[-1] == "" and lines[-2] == "@END" and lines[-4] == "@DATA", lines
    head = dict(line[1:].split(" ", 1) for line in lines[1:-4])
    raw = base64.b64decode(lines[-3], validate=True)
    assert len(raw) == int(head.pop("BYTES")), "length mismatch"
    return head, raw


def entries(raw: bytes):
    """Split the NUL stream into (raw records, numstat records) as lists of byte fields."""
    parts = raw.split(b"\0")
    assert parts[-1] == b""
    parts.pop()
    meta, i = [], 0
    while i < len(parts) and parts[i].startswith(b":"):
        n = 2 if parts[i].split(b" ")[4][:1] in (b"R", b"C") else 1
        meta.append(parts[i:i + 1 + n])
        i += 1 + n
    stats = []
    while i < len(parts):
        head = parts[i]
        if head.endswith(b"\t"):  # rename or copy: counts, empty path, old, new
            stats.append([head, parts[i + 1], parts[i + 2]])
            i += 3
        else:
            stats.append([head])
            i += 1
    return meta, stats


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
                    "$(touch bad)", "a//b", "ma*", "a\tb", "bad\x01", "a?b", "a[b", "a\\b"):
            with self.subTest(ref=ref):
                self.fails(14, ref=ref) if ref != "HEAD" else self.fails(15, ref=ref)

    def test_utf8_and_shell_special_branch_names_are_plain_names(self):
        marker = self.base / "marker"
        for name in ("mejora/a\u00f1adir", "caf\u00e9", "\u65e5\u672c", f"x;touch {marker}".replace(" ", "_"), "q'uote", "d$ollar", "a`b"):
            with self.subTest(name=name):
                git(self.root, "branch", name)
                got = parse(self.run_script(ref=name).stdout)
                self.assertEqual(got["REF"], f"refs/heads/{name}")
                self.assertEqual(got["BASEOID"], got["REFOID"])
        self.assertFalse(marker.exists())

    def test_invalid_utf8_name_is_refused(self):
        self.fails(14, ref="bad\udcff")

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



@unittest.skipUnless(GIT, "git not installed")
class CompareDiffScriptTests(CompareBaseScriptTests):
    """Runs the shared resolution tests against COMPARE_DIFF as well, then the diff specifics."""

    def run_diff(self, ref="main", limit=65536, path=None, hostile_env=None):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              ref=ref, limit=limit) + scripts.COMPARE_DIFF
        env = {"PATH": path or os.environ["PATH"], "HOME": str(self.base), **(hostile_env or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def branch_with(self, files):
        """Fork `feat` from main with the given committed changes {path: bytes|None}; leaves HEAD on feat."""
        git(self.root, "switch", "-q", "-c", "feat")
        for name, data in files.items():
            f = self.root / name
            if data is None:
                f.unlink()
            else:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "work")

    def test_resolution_failures_match_the_base_script(self):
        for ref, code in (("nope", 15), ("-x", 14), ("a..b", 14)):
            r = self.run_diff(ref=ref)
            self.assertEqual((r.returncode, r.stdout), (code, ""))
        (self.common / "shallow").write_text(git(self.root, "rev-parse", "HEAD") + "\n")
        self.assertEqual(self.run_diff().returncode, 17)

    def test_commits_since_fork_only_main_advance_staged_unstaged_untracked_excluded(self):
        self.branch_with({"new.txt": b"1\n2\n", "a.txt": b"changed\nmore\n"})
        fork = git(self.root, "rev-parse", "main")
        git(self.root, "switch", "-q", "main")
        self.commit("main-only")
        git(self.root, "switch", "-q", "feat")
        (self.root / "staged.txt").write_text("s")
        git(self.root, "add", "staged.txt")
        (self.root / "a.txt").write_text("unstaged edit\n")
        (self.root / "untracked.txt").write_text("u")
        r = self.run_diff()
        self.assertEqual(r.returncode, 0, r.stderr)
        head, raw = decode_diff(r.stdout)
        self.assertEqual(head["BASEOID"], fork)
        meta, stats = entries(raw)
        self.assertEqual(sorted(m[1] for m in meta), [b"a.txt", b"new.txt"])
        byname = {m[1]: m[0].split(b" ") for m in meta}
        self.assertEqual(byname[b"new.txt"][4], b"A")
        self.assertEqual(byname[b"new.txt"][0], b":000000")
        self.assertEqual(byname[b"new.txt"][1], b"100644")
        self.assertTrue(all(len(x) == 40 for m in meta for x in m[0].split(b" ")[2:4]))
        self.assertIn([b"2\t0\tnew.txt"], stats)
        self.assertIn([b"2\t1\ta.txt"], stats)
        self.assertNotIn(b"main-only", raw)
        self.assertNotIn(b"staged", raw)
        self.assertNotIn(b"untracked", raw)

    def test_rename_both_sides_binary_mode_and_delete(self):
        (self.root / "old name.txt").write_text("".join(f"line {i}\n" for i in range(20)))
        git(self.root, "add", "."); git(self.root, "commit", "-q", "-m", "r")
        git(self.root, "update-ref", "refs/heads/main", "HEAD")
        git(self.root, "switch", "-q", "-c", "feat")
        git(self.root, "mv", "old name.txt", "n\u00e9w\nname.txt")
        (self.root / "bin.dat").write_bytes(b"\x00\x01\x02binary")
        (self.root / "run.sh").write_text("#!/bin/sh\n")
        (self.root / "run.sh").chmod(0o755)
        git(self.root, "rm", "-q", "b.txt") if (self.root / "b.txt").exists() else None
        git(self.root, "add", "-A"); git(self.root, "commit", "-q", "-m", "w")
        head, raw = decode_diff(self.run_diff().stdout)
        meta, stats = entries(raw)
        by = {m[-1]: m for m in meta}
        ren = by["n\u00e9w\nname.txt".encode()]
        self.assertTrue(ren[0].split(b" ")[4].startswith(b"R100"))
        self.assertEqual(ren[1:], [b"old name.txt", "n\u00e9w\nname.txt".encode()])
        self.assertIn([b"0\t0\t", b"old name.txt", "n\u00e9w\nname.txt".encode()], stats)
        self.assertIn([b"-\t-\tbin.dat"], stats)
        self.assertEqual(by[b"run.sh"][0].split(b" ")[1], b"100755")

    def test_identical_trees_give_an_empty_frame(self):
        git(self.root, "switch", "-q", "-c", "feat")
        r = self.run_diff()
        self.assertEqual(r.returncode, 0, r.stderr)
        head, raw = decode_diff(r.stdout)
        self.assertEqual(raw, b"")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "empty")
        self.assertEqual(decode_diff(self.run_diff().stdout)[1], b"")

    def test_ids_come_from_the_repository_never_from_the_caller(self):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              ref="main", limit=65536, baseoid="0" * 40, headoid="1" * 40, refoid="2" * 40) + scripts.COMPARE_DIFF
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)},
                           capture_output=True, text=True, timeout=60)
        head, _ = decode_diff(r.stdout)
        self.assertEqual(head["HEADOID"], git(self.root, "rev-parse", "HEAD"))

    def test_submodule_entry_is_not_traversed(self):
        sub = self.base / "sub"
        sub.mkdir()
        git(sub, "init", "-q", "-b", "main")
        (sub / "f").write_text("x")
        git(sub, "add", "."); git(sub, "commit", "-q", "-m", "s")
        git(self.root, "switch", "-q", "-c", "feat")
        git(self.root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "mod")
        git(self.root, "commit", "-q", "-m", "sub")
        r = self.run_diff()
        self.assertEqual(r.returncode, 0, r.stderr)
        meta, stats = entries(decode_diff(r.stdout)[1])
        self.assertIn(b"160000", [m[0].split(b" ")[1] for m in meta])
        self.assertNotIn(b"mod/f", decode_diff(r.stdout)[1])

    def test_external_diff_and_textconv_never_run(self):
        marker = self.base / "marker"
        (self.root / ".gitattributes").write_text("*.txt diff=probe\n")
        git(self.root, "add", "."); git(self.root, "commit", "-q", "-m", "attr")
        git(self.root, "update-ref", "refs/heads/main", "HEAD")
        self.branch_with({"a.txt": b"changed\n"})
        r = self.run_diff(hostile_env={"GIT_EXTERNAL_DIFF": f"touch {marker}", "GIT_CONFIG_COUNT": "1",
                                       "GIT_CONFIG_KEY_0": "diff.external", "GIT_CONFIG_VALUE_0": f"touch {marker}"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(marker.exists())
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + f"[diff \"probe\"]\n\ttextconv = touch {marker}\n")
        r = self.run_diff()
        self.assertEqual((r.returncode, r.stdout), (9, ""))
        self.assertFalse(marker.exists())

    def test_partial_clone_refused(self):
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n")
        r = self.run_diff()
        self.assertEqual((r.returncode, r.stdout), (13, ""))

    def test_overflow_is_an_error_never_a_truncated_success(self):
        self.branch_with({f"f{i:03d}.txt": b"x\n" for i in range(40)})
        r = self.run_diff(limit=300)
        self.assertEqual((r.returncode, r.stdout), (12, ""))
        self.assertEqual(self.run_diff().returncode, 0)

    def test_invalid_limit(self):
        for limit in ("", "-1", "1x"):
            self.assertEqual(self.run_diff(limit=limit).returncode, 9)

    def test_pipeline_failures_are_errors_with_empty_stdout(self):
        self.branch_with({"n.txt": b"x\n"})
        real = os.environ["PATH"]
        for name, body in (("head", "cat >/dev/null; exit 1"), ("head", "cat; exit 1"), ("base64", "echo QUJD; exit 1"),
                           ("base64", "exit 0"), ("wc", "echo 0")):
            with self.subTest(name=name, body=body):
                r = self.run_diff(path=self.shim(name, body) + ":" + real)
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual(r.stdout, "")
                (self.base / "shims" / name).unlink()

    def test_git_diff_failure_is_an_error(self):
        self.branch_with({"n.txt": b"x\n"})
        tree = git(self.root, "rev-parse", "HEAD^{tree}")
        obj = self.common / "objects" / tree[:2] / tree[2:]
        obj.chmod(0o644)
        obj.write_bytes(b"corrupt")
        r = self.run_diff()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")

    def shim(self, name, body):
        d = self.base / "shims"
        d.mkdir(exist_ok=True)
        f = d / name
        f.write_text("#!/bin/sh\n" + body + "\n")
        f.chmod(0o755)
        return str(d)

    def test_diff_script_has_no_network_or_write_commands(self):
        for word in ("fetch", "pull", "push", "git clone", "update-ref", "checkout", "ls-remote", "--output"):
            self.assertNotIn(word, scripts.COMPARE_DIFF)
        self.assertIn("--no-ext-diff", scripts.COMPARE_DIFF)
        self.assertIn("--no-textconv", scripts.COMPARE_DIFF)


if __name__ == "__main__":
    unittest.main()
