import unittest

from src.service.git_diff import GitDiffError, parse_file_diff

HEADER = b"diff --git a/f.txt b/f.txt\nindex 1111111..2222222 100644\n--- a/f.txt\n+++ b/f.txt\n"


class ParseFileDiffTests(unittest.TestCase):
    def test_numbering_of_context_added_and_deleted_lines(self):
        diff = parse_file_diff(HEADER + b"@@ -1,3 +1,3 @@ section\n one\n-two\n+TWO\n three\n")
        self.assertEqual(len(diff.hunks), 1)
        hunk = diff.hunks[0]
        self.assertEqual((hunk.old_start, hunk.old_count, hunk.new_start, hunk.new_count), (1, 3, 1, 3))
        self.assertEqual(hunk.section, "section")
        got = [(line.kind, line.text, line.old_no, line.new_no) for line in hunk.lines]
        self.assertEqual(got, [
            ("context", "one", 1, 1), ("deleted", "two", 2, None), ("added", "TWO", None, 2), ("context", "three", 3, 3),
        ])
        self.assertEqual((diff.additions, diff.deletions), (1, 1))

    def test_default_count_is_one(self):
        diff = parse_file_diff(HEADER + b"@@ -4 +4 @@\n-a\n+b\n")
        self.assertEqual((diff.hunks[0].old_count, diff.hunks[0].new_count), (1, 1))

    def test_zero_range_addition_numbers_from_the_next_line(self):
        diff = parse_file_diff(b"@@ -0,0 +1,2 @@\n+a\n+b\n")
        self.assertEqual([(l.old_no, l.new_no) for l in diff.hunks[0].lines], [(None, 1), (None, 2)])

    def test_zero_range_deletion_and_insertion_after_a_line(self):
        diff = parse_file_diff(b"@@ -1,2 +0,0 @@\n-a\n-b\n")
        self.assertEqual([(l.old_no, l.new_no) for l in diff.hunks[0].lines], [(1, None), (2, None)])
        diff = parse_file_diff(b"@@ -3,0 +4,1 @@\n+x\n")
        self.assertEqual([(l.old_no, l.new_no) for l in diff.hunks[0].lines], [(None, 4)])

    def test_two_hunks_keep_their_own_numbers(self):
        diff = parse_file_diff(b"@@ -1,2 +1,2 @@\n a\n-b\n+c\n@@ -10 +10,2 @@\n z\n+y\n")
        self.assertEqual([len(h.lines) for h in diff.hunks], [3, 2])
        self.assertEqual(diff.hunks[1].lines[1].new_no, 11)

    def test_truncated_or_inconsistent_hunk_is_rejected(self):
        for bad in (b"@@ -1,3 +1,3 @@\n a\n-b\n", b"@@ -1,1 +1,1 @@\n a\n b\n", b"@@ -1,x +1 @@\n a\n"):
            with self.subTest(bad=bad):
                with self.assertRaises(GitDiffError):
                    parse_file_diff(bad)


M = b"\\ No newline at end of file\n"


def ends(diff):
    return [(line.kind, line.text, line.ending) for line in diff.hunks[0].lines]


class LineEndingTests(unittest.TestCase):
    def test_lf_and_crlf_are_explicit_and_cr_is_not_text(self):
        diff = parse_file_diff(b"@@ -1,2 +1,2 @@\n a\r\n-b\n+c\r\n")
        self.assertEqual(ends(diff), [("context", "a", "crlf"), ("deleted", "b", "lf"), ("added", "c", "crlf")])

    def test_blank_and_unicode_lines(self):
        diff = parse_file_diff("@@ -1,2 +1,2 @@\n \n-caf\u00e9 \u2603\n+\r\n".encode())
        self.assertEqual(ends(diff), [("context", "", "lf"), ("deleted", "caf\u00e9 \u2603", "lf"), ("added", "", "crlf")])

    def test_marker_on_old_side_only(self):
        diff = parse_file_diff(b"@@ -1 +1 @@\n-a\n" + M + b"+a\n")
        self.assertEqual(ends(diff), [("deleted", "a", "none"), ("added", "a", "lf")])
        self.assertEqual(diff.hunks[0].lines[1].new_no, 1)

    def test_marker_on_new_side_only(self):
        diff = parse_file_diff(b"@@ -1 +1 @@\n-a\n+a\n" + M)
        self.assertEqual(ends(diff), [("deleted", "a", "lf"), ("added", "a", "none")])

    def test_marker_on_both_sides_and_on_context(self):
        diff = parse_file_diff(b"@@ -1 +1 @@\n-a\n" + M + b"+b\n" + M)
        self.assertEqual([l[2] for l in ends(diff)], ["none", "none"])
        diff = parse_file_diff(b"@@ -1,2 +1,2 @@\n-a\n+b\n z\n" + M)
        self.assertEqual(ends(diff)[-1], ("context", "z", "none"))

    def test_marker_keeps_trailing_cr_as_content_and_numbers_do_not_move(self):
        diff = parse_file_diff(b"@@ -1,2 +1,2 @@\n a\n z\r\n" + M)
        self.assertEqual(ends(diff), [("context", "a", "lf"), ("context", "z\r", "none")])
        self.assertEqual([l.old_no for l in diff.hunks[0].lines], [1, 2])
        self.assertEqual((diff.hunks[0].old_count, diff.hunks[0].new_count), (2, 2))

    def test_illegal_markers_are_rejected_without_input(self):
        secret = "s3cretvalue"
        cases = [
            b"@@ -1 +1 @@\n-a\n" + M + M + b"+b\n",  # repeated
            M + b"@@ -1 +1 @@\n-a\n+b\n",  # orphan before a hunk
            b"@@ -1 +1 @@\n" + M + b"-a\n+b\n",  # at the start of a hunk
            b"@@ -1 +1 @@\n-a\n+b\n" + M + M,  # repeated at the end
            b"@@ -1 +1 @@\n-a\n+b\n" + M + M + b"@@ -5 +5 @@\n-c\n+d\n",
            b"@@ -1 +1 @@\n-a\n+b\n\\ No newline at end of file " + secret.encode() + b"\n",
            b"@@ -1 +1 @@\n-a\n\\ Kein Zeilenumbruch am Dateiende\n+b\n",
            b"@@ -1 +1 @@\n-a\n+b\n" + M[:-1],  # no final newline
        ]
        for bad in cases:
            with self.subTest(bad=bad):
                with self.assertRaises(GitDiffError) as ctx:
                    parse_file_diff(bad)
                self.assertNotIn(secret, str(ctx.exception))

    def test_invalid_utf8_has_fixed_error_and_raw_patch_is_kept(self):
        with self.assertRaises(GitDiffError) as ctx:
            parse_file_diff(b"@@ -1 +1 @@\n-a\n+\xff\xfe secret\n")
        self.assertNotIn("secret", str(ctx.exception))
        raw = b"@@ -1 +1 @@\n-a\r\n" + M + b"+b\n"
        self.assertEqual(parse_file_diff(raw).patch, raw)


if __name__ == "__main__":
    unittest.main()
