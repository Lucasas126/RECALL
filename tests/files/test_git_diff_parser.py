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


if __name__ == "__main__":
    unittest.main()
