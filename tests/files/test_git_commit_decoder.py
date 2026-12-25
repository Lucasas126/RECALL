"""Commit detail decoder on real script output and on hand-made envelopes (synthetic repositories only)."""
import base64
import os
import subprocess
import unittest

from src.service import git_project_scripts as scripts
from src.service.git_commit import (EMPTY_TREES, CommitRequestError, GitCommitError, commit_request, decode_commit)
from src.service.git_compare import CompareTooLarge
from tests.files import test_git_commit_diff_script as script_tests
from tests.files.test_git_commit_diff_script import GIT, LIMIT, git

Base = script_tests.CommitDiffScriptTests


@unittest.skipUnless(GIT, "git not installed")
class CommitDecoderTests(unittest.TestCase):
    setUp = Base.setUp
    commit = Base.commit
    run_script = Base.run_script
    def script_text(self, commit, parent=""):
        r = self.run_script(commit, parent)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def octopus(self):
        self.commit("root")
        ids = []
        for name in ("a", "b", "c"):
            git(self.root, "switch", "-q", "-c", name, "main")
            ids.append(self.commit(name, name=f"{name}.txt"))
            git(self.root, "switch", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "octopus", *("a", "b", "c"))
        return ids, git(self.root, "rev-parse", "HEAD")

    def test_three_parent_merge_selection_and_default(self):
        ids, merge = self.octopus()
        for index in (None, 1, 2, 3, 4):
            with self.subTest(parent=index):
                d = decode_commit(self.script_text(merge, "" if index is None else str(index)), LIMIT, merge, index)
                chosen = index or 1
                self.assertEqual((d.parent, d.base_oid), (chosen, d.commit.parents[chosen - 1]))
        a = decode_commit(self.script_text(merge, "2"), LIMIT, merge, 2)
        b = decode_commit(self.script_text(merge, "3"), LIMIT, merge, 3)
        self.assertEqual(len(a.commit.parents), 4)  # main plus the three branches
        self.assertNotEqual({f.path for f in a.comparison.files}, {f.path for f in b.comparison.files})
        self.assertEqual(b.parent, 3)

    def test_normal_root_and_sha256(self):
        first = self.commit("one")
        second = self.commit("two")
        d = decode_commit(self.script_text(second), LIMIT, second)
        self.assertEqual((d.parent, d.base_oid, d.commit.subject, d.comparison.totals.files), (1, first, "two", 1))
        root = decode_commit(self.script_text(first), LIMIT, first)
        self.assertEqual((root.parent, root.base_oid, root.commit.parents), (None, EMPTY_TREES[40], ()))
        self.assertEqual(root.base_oid, git(self.root, "hash-object", "-t", "tree", "/dev/null"))

    def test_sha256_root_empty_tree(self):
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        oid = self.commit()
        d = decode_commit(self.script_text(oid), LIMIT, oid)
        self.assertEqual(d.base_oid, EMPTY_TREES[64])
        self.assertEqual(d.base_oid, git(self.root, "hash-object", "-t", "tree", "/dev/null"))

    def test_request_mismatches_are_rejected(self):
        ids, merge = self.octopus()
        text = self.script_text(merge, "2")
        for commit, parent in ((merge, 1), (merge, None), (merge, 3), (ids[0], 2), ("a" * 64, 2)):
            with self.subTest(commit=commit[:6], parent=parent), self.assertRaises(GitCommitError):
                decode_commit(text, LIMIT, commit, parent)

    def test_bad_requests(self):
        for args in (("HEAD",), ("a" * 39,), ("A" * 40,), ("a" * 40, 0), ("a" * 40, 1000), ("a" * 40, True), ("a" * 40, "1"), (5,)):
            with self.subTest(args=args), self.assertRaises(CommitRequestError):
                commit_request(*args)

    def tamper(self, text, key, value):
        lines = text.split("\n")
        i = next(n for n, line in enumerate(lines) if line.startswith(f"@{key}"))
        lines[i] = f"@{key} {value}".rstrip(" ") if value else f"@{key} "
        return "\n".join(lines)

    def test_malformed_envelopes_and_inconsistencies(self):
        ids, merge = self.octopus()
        text = self.script_text(merge, "2")
        p = text.split("\n")[3][len("@PARENTS "):].split(" ")
        meta = base64.b64decode(text.split("\n")[7][len("@META "):])
        bad = {
            "wrong head width": self.tamper(text, "HEADOID", "a" * 64),
            "wrong commit": self.tamper(text, "COMMITOID", "a" * 40),
            "parents reordered": self.tamper(text, "PARENTS", " ".join(reversed(p))),
            "parents shortened": self.tamper(text, "PARENTS", " ".join(p[:2])),
            "base not selected": self.tamper(text, "BASEOID", p[0]),
            "selector zero": self.tamper(text, "PARENT", "0"),
            "selector overflow": self.tamper(text, "PARENT", "4"),
            "selector empty": self.tamper(text, "PARENT", ""),
            "meta not base64": self.tamper(text, "META", "!!!"),
            "meta other record": self.tamper(text, "META", base64.b64encode(meta.replace(b"octopus", b"x")[:-1]).decode()),
            "meta oversize": self.tamper(text, "META", base64.b64encode(b"a" * 20000).decode()),
            "detached bad": self.tamper(text, "DETACHED", "2"),
            "bytes lie": self.tamper(text, "BYTES", "1"),
            "no end": text.replace("@END\n", ""),
            "extra line": text + "x\n",
            "empty": "",
        }
        for name, value in bad.items():
            with self.subTest(name), self.assertRaises(GitCommitError):
                decode_commit(value, LIMIT, merge, 2)

    def test_metadata_with_other_commit_or_extra_records_is_rejected(self):
        a = self.commit("a")
        b = self.commit("b")
        text_b = self.script_text(b)
        meta_a = self.tamper(self.script_text(a), "COMMITOID", a).split("\n")[7]
        swapped = "\n".join(text_b.split("\n")[:7] + [meta_a] + text_b.split("\n")[8:])
        with self.assertRaises(GitCommitError):
            decode_commit(swapped, LIMIT, b)

    def test_protected_rename_is_dropped_before_totals_and_marks_partial(self):
        self.commit("a", name="open.txt")
        self.commit("b", name="secret_old.txt")
        git(self.root, "mv", "secret_old.txt", "plain_new.txt")
        git(self.root, "commit", "-q", "-m", "rename")
        head = git(self.root, "rev-parse", "HEAD")
        text = self.script_text(head)
        shown = decode_commit(text, LIMIT, head)
        self.assertEqual((shown.comparison.partial, [f.old_path for f in shown.comparison.files]), (False, ["secret_old.txt"]))
        hidden = decode_commit(text, LIMIT, head, hide=lambda path: path.startswith("secret"))
        self.assertEqual((hidden.comparison.files, hidden.comparison.totals.files, hidden.comparison.partial), ((), 0, True))
        with self.assertRaises(GitCommitError):
            decode_commit(text, LIMIT, head, hide=lambda path: 1 / 0)

    def test_too_many_files_is_a_size_limit(self):
        for i in range(3):
            (self.root / f"n{i}.txt").write_text("x")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "three")
        head = git(self.root, "rev-parse", "HEAD")
        with self.assertRaises(CompareTooLarge):
            decode_commit(self.script_text(head), LIMIT, head, max_files=2)

    def test_pipeline_failure_prints_nothing(self):
        head = self.commit()
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        real = subprocess.run(["which", "base64"], capture_output=True, text=True).stdout.strip()
        (bin_dir / "base64").write_text(f"#!/bin/sh\nexit 3\n")
        (bin_dir / "base64").chmod(0o755)
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              commit=head, parent="", limit=LIMIT) + scripts.COMMIT_DIFF
        r = subprocess.run(["bash", "-c", text], cwd=self.base, capture_output=True, text=True,
                           env={"PATH": f"{bin_dir}:{os.environ['PATH']}", "HOME": str(self.base)})
        self.assertEqual((r.returncode, r.stdout), (11, ""), real)

    def test_failing_git_log_prints_nothing(self):
        head = self.commit()
        wrap = self.base / "bin"
        wrap.mkdir()
        gitbin = subprocess.run(["which", "git"], capture_output=True, text=True).stdout.strip()
        (wrap / "git").write_text(f'#!/bin/sh\ncase " $* " in *" log "*) exit 5;; esac\nexec {gitbin} "$@"\n')
        (wrap / "git").chmod(0o755)
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              commit=head, parent="", limit=LIMIT) + scripts.COMMIT_DIFF
        r = subprocess.run(["bash", "-c", text], cwd=self.base, capture_output=True, text=True,
                           env={"PATH": f"{wrap}:{os.environ['PATH']}", "HOME": str(self.base)})
        self.assertEqual((r.returncode, r.stdout), (11, ""), r.stderr)

    def test_signature_and_notes_do_not_reach_metadata(self):
        head = self.commit("subject")
        git(self.root, "notes", "add", "-m", "note-marker", head)
        d = decode_commit(self.script_text(head), LIMIT, head)
        self.assertEqual(d.commit.subject, "subject")
        meta = base64.b64decode(self.script_text(head).split("\n")[7][len("@META "):]).decode()
        self.assertNotIn("note-marker", meta)

    def test_no_shell_eval_in_script(self):
        self.assertNotIn("eval", scripts.COMMIT_DIFF)



del Base  # imported only for its helpers, must not be collected again here
