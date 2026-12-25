"""Pure decoder and porcelain v2 parser of the Git status wire format (no Git, no files)."""
import base64
import unittest

from src.service.git_status import GitStatusError, StatusTooLarge, decode_envelope, parse_status

OID = "a" * 40
SUB = "N..."
H = f"{OID} {OID}"


def wire(raw: bytes, n=None, data=None) -> str:
    enc = base64.b64encode(raw).decode() if data is None else data
    return f"@STATUS 1\n@BYTES {len(raw) if n is None else n}\n@DATA\n{enc}\n@END\n"


def records(*items: str, head="main", extra=()) -> bytes:
    head_lines = [f"# branch.oid {OID}", f"# branch.head {head}", *extra]
    return b"".join(x.encode() + b"\0" for x in [*head_lines, *items])


def entry(x, path):
    return f"1 {x} {SUB} 100644 100644 100644 {H} {path}"


class EnvelopeTests(unittest.TestCase):
    def test_round_trip_including_empty_and_binary(self):
        for raw in (b"", b"a\0b\xff\xfe", bytes(range(256)) * 5):
            self.assertEqual(decode_envelope(wire(raw), 4096), raw)

    def test_rejects_malformed_without_echoing_the_input(self):
        SECRET = "SECRET-NAME"
        good = wire(b"x" * 10)
        bad = [
            "", "garbage", good[:-1], good + "\n", good + "extra", good.replace("@STATUS 1", "@STATUS 2"),
            good.replace("@END", "@FIN"), good.replace("@DATA", "@DAT"), wire(b"abc", n=4), wire(b"abc", n=2),
            wire(b"abc", n="03"), wire(b"abc", n="-3"), wire(b"abc", n=" 3"), wire(b"abc", data="YWJj\nYWJj"),
            wire(b"abc", data="YWJ"), wire(b"abc", data="YWJj=="), wire(b"abc", data="YW Jj"), wire(b"abc", data="YWJj\r"),
            wire(b"abc", data=SECRET), wire(b"abc", n=SECRET), "@STATUS 1\n@BYTES 3\n@DATA\nYWJj\n@END\n\n",
        ]
        for text in bad:
            with self.subTest(text=text[:30]):
                with self.assertRaises(GitStatusError) as cm:
                    decode_envelope(text, 4096)
                self.assertNotIn(SECRET, str(cm.exception))
                self.assertNotIn("YWJj", str(cm.exception))

    def test_overflow_is_rejected_before_decoding(self):
        with self.assertRaises(GitStatusError):
            decode_envelope(wire(b"x" * 100), 99)
        with self.assertRaises(GitStatusError):  # declares a small size but ships far more data
            decode_envelope(wire(b"x" * 100, n=3), 99)
        self.assertEqual(decode_envelope(wire(b"x" * 99), 99), b"x" * 99)

    def test_non_text_input(self):
        with self.assertRaises(GitStatusError):
            decode_envelope(b"@STATUS 1\n", 10)  # type: ignore[arg-type]


class ParseTests(unittest.TestCase):
    def test_clean_branch(self):
        s = parse_status(records(extra=["# branch.upstream origin/main", "# branch.ab +2 -1"]))
        self.assertEqual((s.head, s.oid, s.detached, s.unborn), ("main", OID, False, False))
        self.assertEqual((s.upstream, s.ahead, s.behind), ("origin/main", 2, 1))
        self.assertEqual(s.entries, ())
        self.assertFalse(s.partial)

    def test_detached_and_unborn(self):
        s = parse_status(records(head="(detached)"))
        self.assertTrue(s.detached)
        self.assertIsNone(s.head)
        raw = b"# branch.oid (initial)\0# branch.head main\0"
        s = parse_status(raw)
        self.assertTrue(s.unborn)
        self.assertIsNone(s.oid)
        self.assertEqual(s.head, "main")

    def test_staged_and_unstaged_at_once(self):
        s = parse_status(records(entry("MM", "a.txt"), entry("A.", "b.txt"), entry(".D", "c.txt"), entry("TM", "d.txt")))
        by = {e.path: e for e in s.entries}
        self.assertEqual((by["a.txt"].staged, by["a.txt"].unstaged), ("modified", "modified"))
        self.assertEqual((by["b.txt"].staged, by["b.txt"].unstaged), ("added", None))
        self.assertEqual((by["c.txt"].staged, by["c.txt"].unstaged), (None, "deleted"))
        self.assertEqual((by["d.txt"].staged, by["d.txt"].unstaged), ("typechange", "modified"))
        self.assertEqual(len(s.entries), 4)  # one entry per path, not one per side
        self.assertTrue(all(e.kind == "changed" for e in s.entries))

    def test_rename_and_copy_carry_both_paths(self):
        raw = records(f"2 R. {SUB} 100644 100644 100644 {H} R100 new name.txt\0old name.txt".replace("\0", "\0"),
                      f"2 .C {SUB} 100644 100644 100644 {H} C75 copy.txt\0src.txt")
        s = parse_status(raw)
        r, c = s.entries
        self.assertEqual((r.kind, r.path, r.orig_path, r.staged), ("renamed", "new name.txt", "old name.txt", "renamed"))
        self.assertEqual((c.kind, c.path, c.orig_path, c.unstaged), ("copied", "copy.txt", "src.txt", "copied"))

    def test_untracked_ignored_and_directory(self):
        s = parse_status(records("? new file.txt", "? dir/", "? nl\nname"))
        self.assertEqual([(e.path, e.kind, e.is_dir) for e in s.entries],
                         [("new file.txt", "untracked", False), ("dir", "untracked", True), ("nl\nname", "untracked", False)])
        self.assertEqual(len(s.entries), 3)  # a directory is a single entry

    def test_conflicts(self):
        for xy in ("DD", "AU", "UD", "UA", "DU", "AA", "UU"):
            raw = records(f"u {xy} {SUB} 100644 100644 100644 100644 {OID} {OID} {OID} f.txt")
            with self.subTest(xy=xy):
                e = parse_status(raw).entries[0]
                self.assertEqual((e.kind, e.path), ("conflict", "f.txt"))

    def test_unusual_paths_are_kept_exactly(self):
        s = parse_status(records(entry("M.", "caf\u00e9 \u2603.txt"), entry("M.", "-dash"), entry("M.", "a b  c ")))
        self.assertEqual([e.path for e in s.entries], ["caf\u00e9 \u2603.txt", "-dash", "a b  c "])

    def test_invalid_utf8_path_is_an_error_not_a_replacement(self):
        raw = records(entry("M.", "x")).replace(b" x\0", b" \xff\xfe\0")
        with self.assertRaises(GitStatusError):
            parse_status(raw)

    def test_filter_omits_entries_and_marks_the_state_partial(self):
        raw = records(entry("M.", "ok.txt"), entry("M.", ".secret/key"), "? .secret/", "? fine",
                      f"2 R. {SUB} 100644 100644 100644 {H} R100 visible.txt\0.secret/old",
                      f"2 R. {SUB} 100644 100644 100644 {H} R100 .secret/new\0visible-old.txt")
        seen = []

        def hide(path):
            seen.append(path)
            return path == ".secret" or path.startswith(".secret/")

        s = parse_status(raw, hide)
        self.assertEqual([e.path for e in s.entries], ["ok.txt", "fine"])
        self.assertTrue(s.partial)
        self.assertIn(".secret/old", seen)
        self.assertIn(".secret/new", seen)
        self.assertIn(".secret", seen)  # directory entries are asked without the trailing slash
        text = repr(s)
        self.assertNotIn("secret", text)  # no hidden path, no count of hidden entries
        self.assertNotIn("hidden", text.lower())

    def test_without_a_filter_nothing_is_partial(self):
        self.assertFalse(parse_status(records(entry("M.", "a"))).partial)

    def test_filter_errors_propagate_as_errors(self):
        def boom(path):
            raise RuntimeError("x")
        with self.assertRaises(GitStatusError):
            parse_status(records(entry("M.", "a")), boom)

    def test_rejects_invalid_records(self):
        cases = [
            b"", b"# branch.head main\0", f"# branch.oid {OID}\0".encode(),
            records("x unknown")[:-1],                      # not NUL terminated
            records(entry("M.", "a"))[:-1],                 # truncated: missing the last NUL
            records("1 M. N... 100644 100644 100644 " + H),  # no path
            records(entry("ZZ", "a")), records(entry("M", "a")), records(entry("..", "a")),
            records(f"2 R. {SUB} 100644 100644 100644 {H} R100 only-one-path"),  # rename without its origin
            records(f"2 R. {SUB} 100644 100644 100644 {H} R100 new\0"),            # empty origin
            records(f"2 R. {SUB} 100644 100644 100644 {H} X100 new\0old"),
            records(f"2 M. {SUB} 100644 100644 100644 {H} R100 new\0old"),
            records("u UU N... 100644 100644 100644 100644 a b c f"),
            records("1 M. N... 100644 100644 100644 x y a"),                       # object ids are hex
            records("1 M. bad 100644 100644 100644 " + H + " a"),
            records(entry("M.", "/abs")), records(entry("M.", "../up")), records(entry("M.", "a/../b")),
            records(entry("M.", "./a")), records(entry("M.", "a//b")), records("? "), records("? /abs"),
            records("! ignored"), records("# branch.weird x"),
            records("# branch.ab +x -y"),
            b"# branch.oid " + OID.encode() + b"\0# branch.head main\0# branch.head main\0",
            b"# branch.oid zz\0# branch.head main\0",
        ]
        for raw in cases:
            with self.subTest(raw=raw[:60]):
                with self.assertRaises(GitStatusError) as cm:
                    parse_status(raw)
                self.assertNotIn(OID, str(cm.exception))

    def test_record_limit(self):
        raw = records(*[f"? f{i}" for i in range(50)])
        with self.assertRaises(StatusTooLarge):
            parse_status(raw, max_entries=49)
        self.assertTrue(issubclass(StatusTooLarge, GitStatusError))
        self.assertEqual(len(parse_status(raw, max_entries=50).entries), 50)


if __name__ == "__main__":
    unittest.main()
