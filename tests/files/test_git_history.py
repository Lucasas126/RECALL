"""Commit history script and parser (synthetic repositories only, no service)."""
import base64
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.service import git_project_scripts as scripts
from src.service.git_history import (GitHistoryError, HistoryRequestError, HistoryTooDeep, decode_history, history_request,
                                     parse_history)

GIT = shutil.which("git")
ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Author One",
    "GIT_AUTHOR_EMAIL": "author@example.invalid", "GIT_COMMITTER_NAME": "Committer", "GIT_COMMITTER_EMAIL": "c@example.invalid",
    "GIT_AUTHOR_DATE": "1700000000 +0000", "GIT_COMMITTER_DATE": "1700000000 +0000",
}
LIMIT = 192 * 1024


def git(cwd, *args, env=None, input=None):
    return subprocess.run([GIT, *args], cwd=cwd, env={**os.environ, **ENV, **(env or {})}, check=True, capture_output=True,
                          text=True, input=input).stdout.strip()


def frame(header: dict, raw: bytes) -> str:
    enc = base64.b64encode(raw).decode()
    return ("@HISTORY 1\n@HEADOID {h}\n@TIPOID {t}\n@SKIP {s}\n@DETACHED {d}\n@BYTES %d\n@DATA\n%s\n@END\n" % (len(raw), enc)).format(
        h=header["h"], t=header["t"], s=header.get("s", 0), d=header.get("d", 0))


def record(oid, parents=(), name="Ann", at="1700000000", subject="msg") -> bytes:
    return b"\0".join([oid.encode(), " ".join(parents).encode(), name.encode(), at.encode(), subject.encode()]) + b"\0"


@unittest.skipUnless(GIT, "git not installed")
class HistoryScriptTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.root = self.base / "proj"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        self.gitdir = self.common = self.root / ".git"
        self.n = 0

    def commit(self, message=None, env=None):
        self.n += 1
        (self.root / f"f{self.n}.txt").write_text(str(self.n))
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", message or f"c{self.n}", env=env)
        return git(self.root, "rev-parse", "HEAD")

    def run_script(self, count=50, skip=0, tip="", limit=LIMIT, env_extra=None):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              count=count, skip=skip, tip=tip, limit=limit) + scripts.HISTORY
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base), **(env_extra or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def page(self, **kw):
        r = self.run_script(**kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        header, raw = decode_history(r.stdout, LIMIT)
        return parse_history(raw, header, kw.get("count", 50))

    def fails(self, code, **kw):
        r = self.run_script(**kw)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)

    def test_first_page_fields_and_no_email_or_body(self):
        first = self.commit("first")
        second = self.commit("second subject\n\nbody line with secret-body\n")
        page = self.page()
        self.assertEqual([c.oid for c in page.commits], [second, first])
        top = page.commits[0]
        self.assertEqual((top.parents, top.author, top.time, top.subject), ((first,), "Author One", 1700000000, "second subject"))
        self.assertEqual(page.commits[1].parents, ())
        self.assertEqual((page.header.tip_oid, page.header.head_oid, page.more, page.next_skip), (second, second, False, None))
        out = self.run_script().stdout
        self.assertNotIn("secret-body", base64.b64decode(out.split("\n")[-3]).decode())
        self.assertNotIn("example.invalid", base64.b64decode(out.split("\n")[-3]).decode())

    def test_pagination_is_stable_when_new_commits_arrive(self):
        ids = [self.commit() for _ in range(5)]
        one = self.page(count=2)
        self.assertEqual([c.oid for c in one.commits], ids[:-3:-1])
        self.assertEqual((one.more, one.next_skip), (True, 2))
        newer = [self.commit(), self.commit()]
        two = self.page(count=2, skip=one.next_skip, tip=one.header.tip_oid)
        self.assertEqual([c.oid for c in two.commits], [ids[2], ids[1]])
        three = self.page(count=2, skip=two.next_skip, tip=one.header.tip_oid)
        self.assertEqual([c.oid for c in three.commits], [ids[0]])
        self.assertEqual((three.more, three.next_skip, three.header.head_oid), (False, None, newer[1]))
        fresh = self.page(count=2)
        self.assertEqual(fresh.commits[0].oid, newer[1])

    def test_merge_commit_has_both_parents_and_every_commit_once(self):
        root = self.commit("root")
        git(self.root, "switch", "-q", "-c", "side")
        side = self.commit("side")
        git(self.root, "switch", "-q", "main")
        main = self.commit("main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        merge = git(self.root, "rev-parse", "HEAD")
        page = self.page()
        self.assertEqual(len(page.commits), 4)
        self.assertEqual({c.oid for c in page.commits}, {root, side, main, merge})
        top = page.commits[0]
        self.assertEqual((top.oid, top.parents), (merge, (main, side)))
        parents = [c for c in page.commits if c.oid == main]
        self.assertEqual(len(parents), 1)

    def test_unicode_name_and_subject(self):
        self.commit("caf\u00e9 \u65e5\u672c \U0001f600", env={"GIT_AUTHOR_NAME": "Jos\u00e9 \u00d1and\u00fa"})
        c = self.page().commits[0]
        self.assertEqual((c.author, c.subject), ("Jos\u00e9 \u00d1and\u00fa", "caf\u00e9 \u65e5\u672c \U0001f600"))

    def test_multiline_first_paragraph_is_one_subject_line(self):
        self.commit("line one\nline two\n\nbody")
        self.assertEqual(self.page().commits[0].subject, "line one line two")

    def test_mailmap_and_replace_refs_are_ignored(self):
        first = self.commit("real")
        (self.root / ".mailmap").write_text("Mapped Name <m@example.invalid> <author@example.invalid>\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "map")
        other = git(self.root, "commit-tree", "-m", "fake", f"{first}^{{tree}}")
        git(self.root, "replace", first, other)
        page = self.page()
        self.assertEqual([c.author for c in page.commits], ["Author One"] * 2)
        self.assertEqual(page.commits[1].oid, first)
        self.assertEqual(page.commits[1].subject, "real")

    def test_detached_head(self):
        first = self.commit()
        git(self.root, "checkout", "-q", "--detach")
        second = self.commit()
        page = self.page()
        self.assertEqual((page.header.detached, [c.oid for c in page.commits]), (True, [second, first]))

    def test_unborn_head(self):
        self.fails(16)

    def test_empty_unborn_detached_is_not_success(self):
        self.commit()
        git(self.root, "checkout", "-q", "--detach")
        (self.gitdir / "HEAD").write_text("0" * 40 + "\n")
        self.fails(11)

    def test_continuation_tip_must_be_reachable_from_head(self):
        self.commit()
        git(self.root, "switch", "-q", "-c", "other")
        stray = self.commit("stray")
        git(self.root, "switch", "-q", "main")
        git(self.root, "branch", "-q", "-D", "other")
        self.fails(21, tip=stray, skip=1)
        tree = git(self.root, "rev-parse", "HEAD^{tree}")
        self.fails(21, tip=tree, skip=1)

    def test_old_tip_that_head_reaches_is_accepted_and_rewritten_tip_is_not(self):
        a = self.commit()
        b = self.commit()
        self.assertEqual([c.oid for c in self.page(tip=a).commits], [a])
        git(self.root, "reset", "-q", "--hard", a)
        self.fails(21, tip=b, skip=1)

    def test_tip_must_be_a_full_object_id_never_an_expression(self):
        self.commit()
        marker = self.base / "marker"
        for tip in ("HEAD", "main", "HEAD~1", "abc1234", f"$(touch {marker})", "--all", "HEAD^{commit}", "A" * 40, "0" * 40 + "x"):
            with self.subTest(tip=tip):
                self.fails(20, tip=tip)
        self.assertFalse(marker.exists())

    def test_zero_or_unknown_tip_and_missing_object(self):
        self.commit()
        self.fails(21, tip="0" * 40)
        self.fails(21, tip="1" * 40)
        self.fails(20, tip="a" * 41)

    def test_bad_numeric_arguments(self):
        self.commit()
        for kw in ({"count": 0}, {"count": 201}, {"count": "x"}, {"count": ""}, {"skip": "-1"}, {"skip": "x"}, {"skip": 12345678},
                   {"limit": ""}, {"limit": "1;touch x"}, {"count": "1 2"}):
            with self.subTest(kw=kw):
                self.fails(9, **kw)

    def test_overflow_over_limit_fails_closed(self):
        self.commit("x" * 3000)
        self.fails(12, limit=100)
        self.assertEqual(len(self.page(limit=4000).commits), 1)

    def test_skip_beyond_history_is_an_empty_final_page(self):
        a = self.commit()
        page = self.page(skip=5, tip=a)
        self.assertEqual((page.commits, page.more), ((), False))

    def test_shallow_and_partial_clone_are_refused(self):
        self.commit()
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n")
        self.fails(13)
        cfg.write_text(cfg.read_text().replace("[extensions]\n\tpartialclone = origin\n", ""))
        (self.common / "shallow").write_text(git(self.root, "rev-parse", "HEAD") + "\n")
        self.fails(17)

    def test_unsafe_config_runs_nothing(self):
        self.commit()
        marker = self.base / "marker"
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + f"[core]\n\tfsmonitor = touch {marker}\n")
        self.fails(9)
        self.assertFalse(marker.exists())

    def test_hostile_environment_and_repository_hooks_are_ignored(self):
        self.commit()
        marker = self.base / "marker"
        hook = self.gitdir / "hooks" / "post-checkout"
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        env = {"GIT_EXTERNAL_DIFF": "false", "GIT_PAGER": f"touch {marker}", "GIT_DIR": str(self.base / "nowhere"),
               "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.pager", "GIT_CONFIG_VALUE_0": f"touch {marker}"}
        self.assertEqual(len(self.page().commits), 1)
        r = self.run_script(env_extra=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(marker.exists())

    def test_script_makes_no_writes(self):
        self.commit()
        before = subprocess.run(["find", str(self.root), "-type", "f", "-newer", str(self.gitdir / "HEAD")], capture_output=True,
                                text=True).stdout
        snapshot = {p: p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()}
        self.page()
        after = {p: p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(snapshot, after, before)

    def test_sha256_repository(self):
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        oid = self.commit()
        self.assertEqual(len(oid), 64)
        self.assertEqual(self.page().commits[0].oid, oid)


class HistoryParserTests(unittest.TestCase):
    A, B, C = "a" * 40, "b" * 40, "c" * 40

    def decode(self, raw, count=50, skip=0, tip=None):
        header, data = decode_history(frame({"h": self.A, "t": tip or self.A, "s": skip}, raw), 1 << 20)
        return parse_history(data, header, count)

    def test_good_page_and_more_flag(self):
        raw = record(self.A, (self.B,)) + record(self.B, (self.C,)) + record(self.C)
        page = self.decode(raw, count=2)
        self.assertEqual((len(page.commits), page.more, page.next_skip), (2, True, 2))
        self.assertEqual(self.decode(raw, count=3).more, False)

    def test_bad_requests(self):
        self.assertEqual(history_request(), (50, 0, ""))
        self.assertEqual(history_request(3, 4, self.A), (3, 4, self.A))
        for args in ((0,), (201,), (True,), ("5",), (1, -1), (1, True), (1, 10_000_000, self.A), (1, 1, ""), (1, 0, "HEAD"),
                     (1, 0, "A" * 40), (1, 0, self.A + "\n"), (1, 0, 5)):
            with self.subTest(args=args), self.assertRaises(HistoryRequestError):
                history_request(*args)

    def test_envelope_violations(self):
        good = frame({"h": self.A, "t": self.A}, record(self.A))
        for bad in ("", good + "x", good.replace("@END", "@END2"), good.replace("@HISTORY 1", "@HISTORY 2"),
                    good.replace(f"@HEADOID {self.A}", "@HEADOID zz"), good.replace("@DETACHED 0", "@DETACHED 2"),
                    good.replace("@SKIP 0", "@SKIP 00"), good.replace("@SKIP 0", "@SKIP 99999999"),
                    good.replace("@BYTES", "@BYTES 9"), good.replace("\n@DATA\n", "\n@DATA\n\n"), good.upper(), "x" * 10_000_000):
            with self.subTest(bad=bad[:40]), self.assertRaises(GitHistoryError):
                decode_history(bad, 1 << 20)
        with self.assertRaises(GitHistoryError):
            decode_history(frame({"h": self.A, "t": "b" * 64}, b""), 1 << 20)
        with self.assertRaises(GitHistoryError):
            decode_history(good, 10)
        with self.assertRaises(GitHistoryError):
            decode_history(None, 10)

    def test_record_violations(self):
        ok = record(self.A)
        for raw in (b"", ok[:-1], ok + b"x", ok + ok, record(self.A, (self.B, self.B)), record(self.A, ("b" * 64,)),
                    record("A" * 40), record(self.A, at="-1"), record(self.A, at="01"), record(self.A, at="x"),
                    record(self.B), record(self.A, name="a\nb"), record(self.A, subject="a\x00b".replace("\x00", "\x01")),
                    record(self.A, subject="a\rb"), record(self.A, (self.A + " ",)), b"\0" * 5):
            if raw == b"":
                self.assertEqual(self.decode(raw).commits, ())
                continue
            with self.subTest(raw=raw[:30]), self.assertRaises(GitHistoryError):
                self.decode(raw, count=1)

    def test_invalid_utf8_surrogates_and_controls(self):
        for name in (b"\xff", "\ud800".encode("utf-8", "surrogatepass"), b"a\x7fb", b"a\tb"):
            raw = b"\0".join([self.A.encode(), b"", name, b"1", b"s"]) + b"\0"
            with self.subTest(name=name), self.assertRaises(GitHistoryError):
                self.decode(raw)
        raw = b"\0".join([self.A.encode(), b"", b"n", b"1", b"a\tb"]) + b"\0"
        self.assertEqual(self.decode(raw).commits[0].subject, "a\tb")

    def test_too_many_records_for_the_page(self):
        raw = record(self.A) + record(self.B) + record(self.C)
        with self.assertRaises(GitHistoryError):
            self.decode(raw, count=1)

    def test_first_page_must_start_at_the_tip(self):
        with self.assertRaises(GitHistoryError):
            self.decode(record(self.B), tip=self.A)

    def test_depth_limit_is_an_error_not_an_end(self):
        raw = record(self.A) + record(self.B)
        with self.assertRaises(HistoryTooDeep):
            self.decode(raw, count=1, skip=9_999_999, tip=self.C)

    def test_error_messages_never_contain_input(self):
        secret = "secret-\u00e9"
        raw = b"\0".join([self.A.encode(), b"", secret.encode(), b"x", b"s"]) + b"\0"
        with self.assertRaises(GitHistoryError) as cm:
            self.decode(raw)
        self.assertNotIn("secret", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class HistoryRequestEchoTests(unittest.TestCase):
    A, B = "a" * 40, "b" * 40

    def frame(self, tip, skip=0, head=None):
        return frame({"h": head or self.A, "t": tip, "s": skip}, b"")

    def test_answer_must_echo_the_request(self):
        decode_history(self.frame(self.A), 1024, 0, "")
        decode_history(self.frame(self.B, 4), 1024, 4, self.B)
        for text, skip, tip in ((self.frame(self.B, 4), 5, self.B), (self.frame(self.B, 4), 4, "c" * 40),
                                (self.frame(self.B), 0, "")):
            with self.subTest(skip=skip, tip=tip), self.assertRaises(GitHistoryError):
                decode_history(text, 1024, skip, tip)


@unittest.skipUnless(GIT, "git not installed")
class HistoryShapeTests(unittest.TestCase):
    setUp = HistoryScriptTests.setUp
    commit = HistoryScriptTests.commit
    run_script = HistoryScriptTests.run_script
    page = HistoryScriptTests.page
    fails = HistoryScriptTests.fails

    def test_tip_of_the_other_object_width_is_refused_before_lookup(self):
        self.commit()
        self.fails(20, tip="a" * 64, skip=1)
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        self.commit()
        self.fails(20, tip="a" * 40, skip=1)

    def test_last_and_empty_pages(self):
        ids = [self.commit() for _ in range(3)]
        last = self.page(count=2, skip=2, tip=ids[2])
        self.assertEqual(([c.oid for c in last.commits], last.more, last.next_skip), ([ids[0]], False, None))
        exact = self.page(count=3)
        self.assertEqual((len(exact.commits), exact.more), (3, False))
        empty = self.page(count=2, skip=3, tip=ids[2])
        self.assertEqual((empty.commits, empty.more, empty.next_skip), ((), False, None))

    def test_tab_and_unicode_subject_roundtrip(self):
        self.commit("a\tb \u00e9\u65e5")
        self.assertEqual(self.page().commits[0].subject, "a\tb \u00e9\u65e5")

    def test_email_and_body_never_reach_the_wire(self):
        self.commit("subject\n\nbody-marker", env={"GIT_AUTHOR_EMAIL": "who@example.invalid"})
        out = base64.b64decode(self.run_script().stdout.split("\n")[-3])
        for marker in (b"body-marker", b"example.invalid", b"Committer", b"@"):
            self.assertNotIn(marker, out)
