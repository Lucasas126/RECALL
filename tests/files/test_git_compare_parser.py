"""Pure comparison decoder and parser, fed with the real output of the script on synthetic repositories and with
hand-built malformed data."""
import base64
import os
import subprocess
import unittest
from dataclasses import replace

from src.service import git_project_scripts as scripts
from src.service.git_compare import (CompareTooLarge, GitCompareError, decode_compare, parse_compare)
from tests.files.test_git_compare_base_script import ENV, GIT, CompareBaseScriptTests, git

LIMIT = 65536


def envelope(raw: bytes, name="feat", oid="a" * 40, **over) -> str:
    f = {"ref": f"refs/heads/{name}", "r": oid, "h": oid, "b": oid, "d": "0", "n": str(len(raw)),
         "data": base64.b64encode(raw).decode()}
    f.update(over)
    return (f"@COMPARE 1\n@REF {f['ref']}\n@REFOID {f['r']}\n@HEADOID {f['h']}\n@BASEOID {f['b']}\n@DETACHED {f['d']}\n"
            f"@BYTES {f['n']}\n@DATA\n{f['data']}\n@END\n")


def rec(old, new, code, *paths, o="1" * 40, n="2" * 40):
    return f":{old} {new} {o} {n} {code}".encode() + b"".join(b"\0" + p for p in paths) + b"\0"


def stat(a, d, *paths):
    if len(paths) == 1:
        return f"{a}\t{d}\t".encode() + paths[0] + b"\0"
    return f"{a}\t{d}\t".encode() + b"\0" + paths[0] + b"\0" + paths[1] + b"\0"


@unittest.skipUnless(GIT, "git not installed")
class RealOutputTests(CompareBaseScriptTests):
    def compare(self, hide=None):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              ref="main", limit=LIMIT) + scripts.COMPARE_DIFF
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)},
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        header, raw = decode_compare(r.stdout, LIMIT, "main")
        return header, raw, parse_compare(raw, header, hide)

    def test_real_repository_all_kinds(self):
        (self.root / "b.txt").write_text("".join(f"line {i}\n" for i in range(20)))
        (self.root / "mode.sh").write_text("x\n")
        (self.root / "link").symlink_to("a.txt")
        (self.root / "tc").write_text("x\n")
        git(self.root, "add", "."); git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "update-ref", "refs/heads/main", "HEAD")
        sub = self.base / "sub"
        sub.mkdir()
        git(sub, "init", "-q", "-b", "main")
        (sub / "f").write_text("x"); git(sub, "add", "."); git(sub, "commit", "-q", "-m", "s")
        git(self.root, "switch", "-q", "-c", "feat")
        git(self.root, "mv", "b.txt", "n\u00e9w\nname.txt")
        (self.root / "mode.sh").chmod(0o755)
        (self.root / "bin.dat").write_bytes(b"\0\1\2bin")
        (self.root / "empty").write_text("")
        (self.root / "tc").unlink(); (self.root / "tc").symlink_to("a.txt")
        (self.root / "a.txt").write_text("changed\nmore\n")
        git(self.root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "mod")
        git(self.root, "add", "-A"); git(self.root, "commit", "-q", "-m", "w")
        header, raw, cmp = self.compare()
        self.assertEqual(header.ref, "main")
        self.assertEqual(header.head_oid, git(self.root, "rev-parse", "HEAD"))
        by = {f.path: f for f in cmp.files}
        self.assertEqual(by["a.txt"].status, "modified")
        self.assertEqual((by["a.txt"].additions, by["a.txt"].deletions), (2, 1))
        ren = by["n\u00e9w\nname.txt"]
        self.assertEqual((ren.status, ren.old_path, ren.additions, ren.deletions), ("renamed", "b.txt", 0, 0))
        self.assertTrue(by["bin.dat"].binary and by["bin.dat"].additions is None)
        self.assertEqual((by["mode.sh"].mode_only, by["mode.sh"].old_mode, by["mode.sh"].new_mode), (True, "100644", "100755"))
        self.assertEqual((by["tc"].status, by["tc"].old_mode, by["tc"].new_mode), ("typechange", "100644", "120000"))
        self.assertEqual((by["empty"].status, by["empty"].additions, by["empty"].binary), ("added", 0, False))
        mod = by["mod"]
        self.assertTrue(mod.submodule and mod.additions is None and not mod.binary and mod.new_mode == "160000")
        self.assertEqual(cmp.totals.binary, 1)
        self.assertEqual(cmp.totals.files, len(cmp.files))
        self.assertFalse(cmp.partial)
        self.assertEqual(cmp.totals.additions, sum(f.additions or 0 for f in cmp.files))

    def test_identical_trees(self):
        git(self.root, "switch", "-q", "-c", "feat")
        header, raw, cmp = self.compare()
        self.assertEqual((raw, cmp.files, cmp.totals.files, cmp.partial), (b"", (), 0, False))

    def test_hidden_either_side_of_a_rename_is_omitted_before_totals(self):
        (self.root / "secret.txt").write_text("".join(f"l{i}\n" for i in range(20)))
        git(self.root, "add", "."); git(self.root, "commit", "-q", "-m", "s")
        git(self.root, "update-ref", "refs/heads/main", "HEAD")
        git(self.root, "switch", "-q", "-c", "feat")
        git(self.root, "mv", "secret.txt", "public.txt")
        (self.root / "other.txt").write_text("1\n2\n3\n")
        git(self.root, "add", "-A"); git(self.root, "commit", "-q", "-m", "w")
        for hidden in ("secret.txt", "public.txt"):
            _, _, cmp = self.compare(hide=lambda p, h=hidden: p == h)
            self.assertEqual([f.path for f in cmp.files], ["other.txt"])
            self.assertEqual((cmp.totals.files, cmp.totals.additions, cmp.partial), (1, 3, True))
            self.assertNotIn(hidden, repr(cmp))
        _, _, cmp = self.compare(hide=lambda p: False)
        self.assertEqual((cmp.totals.files, cmp.partial), (2, False))


class DecodeTests(unittest.TestCase):
    def bad(self, text, **kw):
        with self.assertRaises(GitCompareError) as cm:
            decode_compare(text, LIMIT, **kw)
        self.assertNotIn("secret", str(cm.exception))

    def test_good(self):
        header, raw = decode_compare(envelope(b"abc"), LIMIT, "feat")
        self.assertEqual((header.ref, raw, header.detached), ("feat", b"abc", False))
        header, raw = decode_compare(envelope(b"", oid="f" * 64, d="1"), LIMIT)
        self.assertEqual((raw, header.detached, len(header.base_oid)), (b"", True, 64))

    def test_utf8_reference(self):
        self.assertEqual(decode_compare(envelope(b"", name="mejora/a\u00f1adir"), LIMIT, "mejora/a\u00f1adir")[0].ref, "mejora/a\u00f1adir")

    def test_envelope_and_header_violations(self):
        good = envelope(b"abc")
        for text in (good[:-1], good + "\n", good.replace("@COMPARE 1", "@COMPARE 2"), good.replace("@DATA", "@DAT"),
                     envelope(b"abc", ref="heads/feat"), envelope(b"abc", ref="refs/heads/"), envelope(b"abc", ref="refs/heads/a\x01b"),
                     envelope(b"abc", oid="A" * 40), envelope(b"abc", oid="a" * 39), envelope(b"abc", b="a" * 64),
                     envelope(b"abc", b="0" * 40), envelope(b"abc", d="2"), envelope(b"abc", n="4"), envelope(b"abc", n="03"),
                     envelope(b"abc", n="-1"), envelope(b"abc", data="YWJj\n"), envelope(b"abc", data="YWJ"),
                     envelope(b"abc", n=str(LIMIT + 1)), "x", None):
            with self.subTest(text=str(text)[:60]):
                self.bad(text)
        self.bad(good, ref="other")

    def test_oversized_text_is_refused_before_splitting(self):
        self.bad("@COMPARE 1\n" + "x" * 100000)


class ParseTests(unittest.TestCase):
    header = decode_compare(envelope(b""), LIMIT)[0]

    def parse(self, raw, **kw):
        return parse_compare(raw, self.header, **kw)

    def bad(self, raw, **kw):
        with self.assertRaises(GitCompareError) as cm:
            self.parse(raw, **kw)
        self.assertNotIn("secret", str(cm.exception))

    def test_pairing_is_by_path_not_by_order(self):
        raw = (rec("100644", "100644", "M", b"a") + rec("000000", "100644", "A", b"b") + stat(1, 2, b"b") + stat(3, 4, b"a"))
        files = {f.path: f for f in self.parse(raw).files}
        self.assertEqual((files["a"].additions, files["a"].deletions, files["b"].additions), (3, 4, 1))

    def test_rename_pairs_on_both_sides(self):
        raw = rec("100644", "100644", "R087", b"old", b"new") + stat(1, 1, b"old", b"new")
        self.assertEqual(self.parse(raw).files[0].old_path, "old")
        self.assertEqual(self.parse(b"").files, ())
        self.bad(rec("100644", "100644", "R087", b"old", b"new") + stat(1, 1, b"old", b"other"))
        self.bad(rec("100644", "100644", "R087", b"old", b"new") + stat(1, 1, b"new", b"old"))

    def test_violations(self):
        ok = rec("100644", "100644", "M", b"a")
        for raw in (ok, ok + stat(1, 1, b"a")[:-1], ok + stat(1, 1, b"a") + stat(1, 1, b"b"), ok + stat(1, 1, b"b"),
                    ok + stat(1, 1, b"a") + stat(1, 1, b"a"), ok + b"1\t1\ta\0" + b"x",
                    rec("100644", "100644", "X", b"a") + stat(1, 1, b"a"), rec("100644", "100644", "R", b"a", b"b") + stat(1, 1, b"a", b"b"),
                    rec("100644", "100644", "M9", b"a") + stat(1, 1, b"a"), rec("1006", "100644", "M", b"a") + stat(1, 1, b"a"),
                    rec("100644", "100644", "M", b"a", o="1" * 39) + stat(1, 1, b"a"),
                    rec("100644", "100644", "M", b"/abs") + stat(1, 1, b"/abs"), rec("100644", "100644", "M", b"a/../b") + stat(1, 1, b"a/../b"),
                    rec("100644", "100644", "M", b"") + stat(1, 1, b""), rec("100644", "100644", "M", b"\xff") + stat(1, 1, b"\xff"),
                    rec("000000", "100644", "M", b"a") + stat(1, 1, b"a"), rec("100644", "100644", "A", b"a") + stat(1, 1, b"a"),
                    rec("100644", "000000", "A", b"a") + stat(1, 1, b"a"), rec("100644", "100644", "T", b"a") + stat(1, 1, b"a"),
                    rec("100644", "120000", "M", b"a") + stat(1, 1, b"a"),
                    ok + stat("01", 1, b"a"), ok + stat("x", 1, b"a"), ok + stat("-", 1, b"a"), ok + b"1\t1\0",
                    ok[:-1], b"\0", b"abc"):
            with self.subTest(raw=raw[:50]):
                self.bad(raw)
        self.bad("text")

    def test_binary_gitlink_and_type_change_flags(self):
        raw = (rec("100644", "100644", "M", b"bin") + stat("-", "-", b"bin") + rec("160000", "160000", "M", b"mod") + stat(0, 0, b"mod"))
        raw = rec("100644", "100644", "M", b"bin") + rec("160000", "160000", "M", b"mod") + stat("-", "-", b"bin") + stat(1, 1, b"mod")
        files = {f.path: f for f in self.parse(raw).files}
        self.assertTrue(files["bin"].binary and not files["bin"].submodule)
        self.assertTrue(files["mod"].submodule and files["mod"].additions is None and not files["mod"].binary)

    def test_hide_omits_before_totals_and_never_exposes_counts(self):
        raw = (rec("100644", "100644", "M", b"secret") + rec("100644", "100644", "M", b"ok") + stat(50, 60, b"secret") + stat(1, 2, b"ok"))
        res = self.parse(raw, hide=lambda p: p == "secret")
        self.assertEqual([f.path for f in res.files], ["ok"])
        self.assertEqual((res.totals.files, res.totals.additions, res.totals.deletions, res.partial), (1, 1, 2, True))
        self.assertNotIn("secret", repr(res))
        self.assertNotIn("50", repr(res.totals))

    def test_failing_filter_is_an_error_without_input(self):
        raw = rec("100644", "100644", "M", b"secret") + stat(1, 1, b"secret")
        def boom(p):
            raise RuntimeError("secret detail")
        self.bad(raw, hide=boom)

    def test_too_many_files(self):
        raw = b"".join(rec("100644", "100644", "M", f"f{i}".encode()) for i in range(3)) + b"".join(stat(1, 1, f"f{i}".encode()) for i in range(3))
        with self.assertRaises(CompareTooLarge):
            self.parse(raw, max_files=2)
        self.assertEqual(len(self.parse(raw, max_files=3).files), 3)


if __name__ == "__main__":
    unittest.main()
