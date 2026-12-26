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


A, B = "1" * 40, "2" * 40


def sub(extra: bytes) -> bytes:
    return b"diff --git a/mod b/mod\n" + extra


class MetadataOnlyTests(unittest.TestCase):
    def assertMeta(self, diff, *, binary=False, submodule=False):
        self.assertEqual((diff.binary, diff.submodule), (binary, submodule))
        self.assertEqual((diff.hunks, diff.additions, diff.deletions), ((), 0, 0))

    def test_binary_summary_line(self):
        raw = b"diff --git a/x.bin b/x.bin\nindex 111..222 100644\nBinary files a/x.bin and b/x.bin differ\n"
        diff = parse_file_diff(raw)
        self.assertMeta(diff, binary=True)
        self.assertEqual(diff.patch, raw)

    def test_binary_added_and_deleted_with_dev_null(self):
        self.assertMeta(parse_file_diff(
            b"diff --git a/x b/x\nnew file mode 100644\nindex 000..222\nBinary files /dev/null and b/x differ\n"),
            binary=True)
        self.assertMeta(parse_file_diff(
            b"diff --git a/x b/x\ndeleted file mode 100644\nindex 111..000\nBinary files a/x and /dev/null differ\n"),
            binary=True)

    def test_git_binary_patch_payload_is_not_parsed_or_kept(self):
        raw = b"diff --git a/x b/x\nindex 111..222 100644\nGIT binary patch\nliteral 5\nHcmZ?b\n\nliteral 0\nHcmV?d00001\n\n"
        diff = parse_file_diff(raw)
        self.assertMeta(diff, binary=True)

    def test_binary_line_must_end_the_patch(self):
        with self.assertRaises(GitDiffError):
            parse_file_diff(b"Binary files a/x and b/x differ\n@@ -1 +1 @@\n-a\n+b\n")
        with self.assertRaises(GitDiffError):
            parse_file_diff(b"Binary files a/x and b/x differ\nBinary files a/x and b/x differ\n")

    def test_submodule_added_changed_removed(self):
        added = sub(b"new file mode 160000\nindex 0000000..2222222\n--- /dev/null\n+++ b/mod\n"
                    b"@@ -0,0 +1 @@\n+Subproject commit " + B.encode() + b"\n")
        changed = sub(b"index 1111111..2222222 160000\n--- a/mod\n+++ b/mod\n@@ -1 +1 @@\n"
                      b"-Subproject commit " + A.encode() + b"\n+Subproject commit " + B.encode() + b"\n")
        removed = sub(b"deleted file mode 160000\nindex 1111111..0000000\n--- a/mod\n+++ /dev/null\n"
                      b"@@ -1 +0,0 @@\n-Subproject commit " + A.encode() + b"\n")
        for raw in (added, changed, removed):
            with self.subTest(raw=raw[:30]):
                diff = parse_file_diff(raw)
                self.assertMeta(diff, submodule=True)
                self.assertEqual(diff.patch, raw)

    def test_submodule_on_either_side_of_a_type_change(self):
        self.assertMeta(parse_file_diff(sub(b"old mode 160000\nnew mode 100644\n")), submodule=True)
        self.assertMeta(parse_file_diff(sub(b"old mode 100644\nnew mode 160000\n")), submodule=True)

    def test_text_lookalikes_stay_ordinary_text(self):
        raw = (b"diff --git a/notes.txt b/notes.txt\nindex 111..222 100644\n--- a/notes.txt\n+++ b/notes.txt\n"
               b"@@ -1,2 +1,2 @@\n-Subproject commit " + A.encode() + b"\n+Subproject commit " + B.encode() + b"\n"
               b" Binary files a and b differ\n")
        diff = parse_file_diff(raw)
        self.assertEqual((diff.binary, diff.submodule, diff.additions, diff.deletions), (False, False, 1, 1))
        self.assertEqual(diff.hunks[0].lines[2].text, "Binary files a and b differ")
        mode_text = b"@@ -0,0 +1 @@\n+new file mode 160000\n"
        self.assertFalse(parse_file_diff(mode_text).submodule)

    def test_header_paths_are_not_authority(self):
        raw = b"diff --git a/160000 b/160000\nrename from new file mode 160000\nrename to Binary files x differ\n" \
              b"--- a/160000\n+++ b/160000\n@@ -1 +1 @@\n-a\n+b\n"
        diff = parse_file_diff(raw)
        self.assertEqual((diff.binary, diff.submodule, diff.additions), (False, False, 1))

    def test_unknown_header_line_and_empty_patch_are_rejected(self):
        for bad in (b"hello\n@@ -1 +1 @@\n-a\n+b\n", b"diff --git a/x b/x\nindex 111..222 100644\n"):
            with self.subTest(bad=bad):
                with self.assertRaises(GitDiffError):
                    parse_file_diff(bad)


if __name__ == "__main__":
    unittest.main()
