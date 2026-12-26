"""Strict decoder of the five single-file diff wire frames: synthetic frames and real script outputs, no service."""
import base64
import dataclasses
import os
import subprocess
import unittest

from src.service import git_project_scripts as scripts
from src.service.git_commit import EMPTY_TREES, CommitRequestError
from src.service.git_diff import MAX_PATCH_BYTES, FileDiff
from src.service.git_file_diff import FileDiffTooLarge, GitFileDiffError, decode_file_diff, decode_staged_compare
from tests.files import test_git_unstaged_file_diff_script as base
from tests.files.test_git_unstaged_file_diff_script import GIT, LINES, git

A, B, C, D, E = ("a" * 40, "b" * 40, "c" * 40, "d" * 40, "e" * 40)
PATCH = (b"diff --git a/f b/f\nindex " + B[:7].encode() + b".." + C[:7].encode() + b" 100644\n--- a/f\n+++ b/f\n"
         b"@@ -1,2 +1,2 @@\n keep\n-old\n+new\n")
ADDITION = b"diff --git a/f b/f\nnew file mode 100644\nindex 0000000..ccccccc\n--- /dev/null\n+++ b/f\n@@ -0,0 +1 @@\n+new\n"
BINARY = b"diff --git a/f b/f\nindex 1111111..2222222 100644\nBinary files a/f and b/f differ\n"
MODE = b"diff --git a/f b/f\nold mode 100644\nnew mode 100755\n"
RENAME = (b"diff --git a/old.txt b/new.txt\nsimilarity index 90%\nrename from old.txt\nrename to new.txt\nindex bbbbbbb..ccccccc 100644\n"
          b"--- a/old.txt\n+++ b/new.txt\n@@ -1,2 +1,2 @@\n keep\n-old\n+new\n")

FIELDS = {
    "staged": ("STAGEDDIFF", ["HEADOID", "OLDMODE", "NEWMODE", "OLDOID", "NEWOID", "OLDPATH"]),
    "unstaged": ("UNSTAGEDDIFF", ["HEADOID", "INDEXMODE", "INDEXOID", "OLDPATH"]),
    "net": ("NETDIFF", ["HEADOID", "OLDMODE", "OLDOID", "INDEXMODE", "INDEXOID", "OLDPATH"]),
    "branch": ("BRANCHDIFF", ["REF", "REFOID", "HEADOID", "BASEOID", "OLDMODE", "NEWMODE", "OLDOID", "NEWOID", "OLDPATH"]),
    "commit": ("COMMITFILEDIFF", ["HEADOID", "COMMITOID", "PARENTS", "PARENT", "BASEOID", "OLDMODE", "NEWMODE", "OLDOID", "NEWOID", "OLDPATH"]),
}
DEFAULTS = {
    "staged": dict(HEADOID=A, OLDMODE="100644", NEWMODE="100644", OLDOID=B, NEWOID=C, OLDPATH=""),
    "unstaged": dict(HEADOID=A, INDEXMODE="100644", INDEXOID=C, OLDPATH=""),
    "net": dict(HEADOID=A, OLDMODE="100644", OLDOID=B, INDEXMODE="100644", INDEXOID=C, OLDPATH=""),
    "branch": dict(REF="refs/heads/topic", REFOID=D, HEADOID=A, BASEOID=E, OLDMODE="100644", NEWMODE="100644", OLDOID=B, NEWOID=C, OLDPATH=""),
    "commit": dict(HEADOID=A, COMMITOID=D, PARENTS=f"{E} {B}", PARENT="1", BASEOID=E, OLDMODE="100644", NEWMODE="100644",
                   OLDOID=B, NEWOID=C, OLDPATH=""),
}
ASKED = {"staged": {}, "unstaged": {}, "net": {}, "branch": dict(ref="topic"), "commit": dict(commit=D)}


def frame(kind, raw=PATCH, changed="1", size=None, data=None, **over):
    tag, keys = FIELDS[kind]
    values = {**DEFAULTS[kind], **over}
    lines = [f"@{tag} 1"]
    for key in keys:
        lines.append(f"@{key} {values[key]}")  # an empty value keeps the space, as the scripts print it
    lines += [f"@CHANGED {changed}", f"@BYTES {len(raw) if size is None else size}", "@DATA",
              base64.b64encode(raw).decode() if data is None else data, "@END", ""]
    return "\n".join(lines)


def decode(kind, text=None, **kw):
    return decode_file_diff(text if text is not None else frame(kind), kind, **{**ASKED[kind], **kw})


def refused(test, kind, text, **kw):
    with test.assertRaises(GitFileDiffError):
        decode(kind, text, **kw)


class SyntheticFrameTests(unittest.TestCase):
    def test_every_kind_decodes_to_a_dto_without_the_raw_patch(self):
        for kind in FIELDS:
            with self.subTest(kind=kind):
                got = decode(kind)
                self.assertEqual((got.kind, got.changed, got.diff.additions, got.diff.deletions), (kind, True, 1, 1))
                self.assertIsNone(got.diff.patch)
                self.assertNotIn("diff --git", repr(got))
                self.assertNotIn("patch", {f.name for f in dataclasses.fields(got)})

    def test_fields_are_exposed_per_kind(self):
        got = decode("commit")
        self.assertEqual((got.head_oid, got.commit_oid, got.parent, got.base_oid, got.old_mode, got.new_mode, got.old_oid, got.new_oid),
                         (A, D, 1, E, "100644", "100644", B, C))
        got = decode("branch")
        self.assertEqual((got.ref, got.ref_oid, got.head_oid, got.base_oid, got.old_oid, got.new_oid), ("topic", D, A, E, B, C))
        got = decode("net")
        self.assertEqual((got.head_oid, got.old_mode, got.old_oid, got.new_mode, got.new_oid), (A, "100644", B, None, None))  # HEAD blob; the working tree is not described
        got = decode("unstaged")
        self.assertEqual((got.head_oid, got.old_mode, got.old_oid, got.new_mode, got.new_oid), (A, "100644", C, None, None))  # the index entry
        for kind in ("unstaged", "net"):  # an index entry is never presented as the working tree
            for change in (None, "D"):
                with self.subTest(kind=kind, change=change):
                    got = decode(kind, frame(kind, ADDITION if False else PATCH) if change is None else
                                 frame(kind, b"diff --git a/f b/f\ndeleted file mode 100644\nindex " + (C if kind == "unstaged" else B)[:7].encode()
                                       + b"..0000000\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"), change=change)
                    self.assertEqual((got.new_mode, got.new_oid), (None, None))
        self.assertEqual((decode("staged").head_oid, decode("unstaged").head_oid), (A, A))

    def test_the_dto_is_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            decode("net").changed = False
        self.assertIsInstance(decode("net").diff, FileDiff)

    def test_unchanged_has_an_empty_payload_and_equal_sides(self):
        for kind, same in (("staged", dict(OLDOID=C)), ("branch", dict(OLDOID=C)), ("commit", dict(OLDOID=C)), ("unstaged", {}),
                           ("net", {})):
            with self.subTest(kind=kind):
                got = decode(kind, frame(kind, b"", "0", **same))
                self.assertEqual((got.changed, got.diff), (False, None))

    def test_unchanged_and_changed_that_contradict_themselves_are_malformed(self):
        cases = [("staged", frame("staged", PATCH, "0", OLDOID=C)), ("staged", frame("staged", b"", "0")),  # payload; sides differ
                 ("branch", frame("branch", b"", "0", NEWMODE="100755", OLDOID=C)), ("commit", frame("commit", b"", "0")),
                 ("unstaged", frame("unstaged", PATCH, "0")), ("unstaged", frame("unstaged", b"", "1")),
                 ("staged", frame("staged", b"", "1", OLDOID=C)), ("staged", frame("staged", PATCH, "1", OLDOID=C)),  # equal sides
                 ("net", frame("net", b"", "1"))]
        for kind, text in cases:
            with self.subTest(kind=kind, text=text[:40]):
                refused(self, kind, text)

    def test_changed_must_be_zero_or_one(self):
        for value in ("2", "", "true", "01", " 1"):
            with self.subTest(value=value):
                refused(self, "net", frame("net", changed=value))

    def test_binary_and_mode_only_results(self):
        got = decode("staged", frame("staged", BINARY))
        self.assertEqual((got.diff.binary, got.diff.hunks, got.diff.additions), (True, (), None))
        got = decode("staged", frame("staged", MODE, NEWMODE="100755", OLDOID=C))
        self.assertEqual((got.diff.hunks, got.diff.binary, got.old_mode, got.new_mode), ((), False, "100644", "100755"))

    def test_the_patch_must_agree_with_the_ids(self):
        refused(self, "staged", frame("staged", MODE))  # different content, but the patch has no content change
        refused(self, "staged", frame("staged", PATCH, NEWMODE="100755", OLDOID=C))  # same id, a content patch
        refused(self, "staged", frame("staged", BINARY, NEWMODE="100755", OLDOID=C))

    def test_commit_selectors_bind_the_answer_to_the_request(self):
        self.assertEqual(decode("commit").parent, 1)
        self.assertEqual(decode("commit", frame("commit", PARENT="2", BASEOID=B), parent=2).base_oid, B)
        for kw in (dict(parent=0), dict(parent=1000), dict(parent="1"), dict(parent=True), dict(commit="x"), dict(commit=D.upper())):
            with self.subTest(kw=kw), self.assertRaises(CommitRequestError):
                decode("commit", **kw)
        for kw in (dict(parent=2), dict(commit=E)):
            with self.subTest(kw=kw):
                refused(self, "commit", None, **kw)
        for over in (dict(PARENT="3", BASEOID=B), dict(PARENT="0"), dict(PARENT="01"), dict(PARENT=""), dict(PARENT="2"),
                     dict(BASEOID=B), dict(PARENTS=f"{E} {E}"), dict(PARENTS=f"{E} {B[:39]}"), dict(PARENTS=f"{E}  {B}"),
                     dict(COMMITOID=E), dict(HEADOID="A" * 40), dict(HEADOID="a" * 64)):
            with self.subTest(over=over):
                refused(self, "commit", frame("commit", **over))

    def test_third_parent_and_wide_ids(self):
        got = decode("commit", frame("commit", PARENTS=f"{E} {B} {A}", PARENT="3", BASEOID=A), parent=3)
        self.assertEqual((got.parent, got.base_oid), (3, A))
        n = "9" * 64
        got = decode("commit", frame("commit", COMMITOID="8" * 64, PARENTS="7" * 64, BASEOID="7" * 64, HEADOID=n, OLDOID="6" * 64,
                                      NEWOID="5" * 64), commit="8" * 64)
        self.assertEqual((got.base_oid, got.new_oid), ("7" * 64, "5" * 64))
        refused(self, "commit", frame("commit", COMMITOID="8" * 64, PARENTS="7" * 64, BASEOID="7" * 64, HEADOID=n), commit="8" * 64)

    def test_root_commit_takes_no_parent_and_is_an_addition(self):
        tree = EMPTY_TREES[40]
        root = dict(PARENTS="", PARENT="", BASEOID=tree, OLDMODE="", OLDOID="")
        got = decode("commit", frame("commit", ADDITION, **root))
        self.assertEqual((got.parent, got.old_mode, got.old_oid, got.base_oid, got.new_oid, got.diff.additions),
                         (None, None, None, tree, C, 1))
        refused(self, "commit", frame("commit", ADDITION, **root), parent=1)  # a selector on a root
        for over in (dict(OLDMODE="100644", OLDOID=B), dict(BASEOID=E), dict(PARENT="1")):
            with self.subTest(over=over):
                refused(self, "commit", frame("commit", ADDITION, **{**root, **over}))
        refused(self, "commit", frame("commit", b"", "0", **root))  # an addition is never unchanged
        refused(self, "commit", frame("commit", ADDITION, **{**root, "NEWMODE": "120000"}))  # a root symlink

    def test_an_addition_is_only_valid_for_a_root_commit(self):
        refused(self, "branch", frame("branch", ADDITION, OLDMODE="", OLDOID=""))
        refused(self, "staged", frame("staged", ADDITION, OLDMODE="", OLDOID=""))
        refused(self, "commit", frame("commit", ADDITION, OLDMODE="", OLDOID=""))

    def test_change_a_and_d_decode_one_sided_frames(self):
        deletion = b"diff --git a/f b/f\ndeleted file mode 100644\nindex bbbbbbb..0000000\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
        gone = dict(NEWMODE="", NEWOID="")
        new = dict(OLDMODE="", OLDOID="")
        for kind in ("branch", "commit"):
            with self.subTest(kind=kind):
                got = decode(kind, frame(kind, ADDITION, **new), change="A")
                self.assertEqual((got.old_mode, got.old_oid, got.new_mode, got.new_oid, got.diff.additions), (None, None, "100644", C, 1))
                got = decode(kind, frame(kind, deletion, **gone), change="D")
                self.assertEqual((got.new_mode, got.new_oid, got.old_oid, got.diff.deletions, got.diff.additions), (None, None, B, 1, 0))

    def test_change_r_decodes_a_rename_of_the_requested_pair(self):
        edit = RENAME
        pure = (b"diff --git a/old.txt b/new.txt\nsimilarity index 100%\nrename from old.txt\nrename to new.txt\n")
        for kind in ("staged", "branch", "commit"):
            with self.subTest(kind=kind):
                got = decode(kind, frame(kind, edit, OLDPATH="old.txt"), change="R", old_path="old.txt", path="new.txt")
                self.assertEqual((got.change, got.old_path, got.old_mode, got.new_mode, got.diff.additions, got.diff.deletions),
                                 ("R", "old.txt", "100644", "100644", 1, 1))
                got = decode(kind, frame(kind, pure, OLDPATH="old.txt", NEWOID=B), change="R", old_path="old.txt", path="new.txt")
                self.assertEqual((got.diff.hunks, got.diff.binary, got.old_oid, got.new_oid), ((), False, B, B))
                mode = pure.replace(b"similarity", b"old mode 100644\nnew mode 100755\nsimilarity")
                got = decode(kind, frame(kind, mode, OLDPATH="old.txt", NEWOID=B, NEWMODE="100755"), change="R", old_path="old.txt", path="new.txt")
                self.assertEqual((got.old_mode, got.new_mode), ("100644", "100755"))
                binary = (b"diff --git a/old.txt b/new.txt\nsimilarity index 90%\nrename from old.txt\nrename to new.txt\n"
                          b"index 1111111..2222222 100644\nBinary files a/old.txt and b/new.txt differ\n")
                self.assertTrue(decode(kind, frame(kind, binary, OLDPATH="old.txt"), change="R", old_path="old.txt", path="new.txt").diff.binary)
        got = decode("branch", frame("branch", RENAME.replace(b"rename from old.txt", b'rename from "a\\"b.txt"').replace(b"rename to new.txt", b'rename to "c\\\\d.txt"'),
                                     OLDPATH='a"b.txt'), change="R", old_path='a"b.txt', path="c\\d.txt")
        self.assertEqual(got.old_path, 'a"b.txt')

    def test_change_r_rejects_everything_that_is_not_that_rename(self):
        pure = b"diff --git a/old.txt b/new.txt\nsimilarity index 100%\nrename from old.txt\nrename to new.txt\n"
        ok = dict(OLDPATH="old.txt")
        kw = dict(change="R", old_path="old.txt", path="new.txt")
        for kind in ("staged", "branch", "commit"):
            cases = [
                (frame(kind, RENAME), kw),  # the frame names no old path
                (frame(kind, RENAME, OLDPATH="other.txt"), kw),
                (frame(kind, RENAME, **ok), {**kw, "old_path": "other.txt"}),
                (frame(kind, RENAME, **ok), {**kw, "path": "other.txt"}),
                (frame(kind, RENAME.replace(b"rename from old.txt", b"rename from x.txt"), **ok), kw),  # patch names another origin
                (frame(kind, RENAME.replace(b"rename to new.txt", b"rename to x.txt"), **ok), kw),
                (frame(kind, PATCH, **ok), kw),  # a plain modification patch
                (frame(kind, ADDITION, OLDMODE="", OLDOID="", **ok), kw),
                (frame(kind, RENAME.replace(b"rename from", b"copy from").replace(b"rename to", b"copy to"), **ok), kw),
                (frame(kind, pure, **ok), kw),  # equal patch, different ids: a pure rename needs equal ids
                (frame(kind, RENAME, NEWOID=B, **ok), kw),  # equal ids but hunks invented
                (frame(kind, b"", "0", **ok), kw),
                (frame(kind, RENAME, OLDMODE="120000", **ok), kw),
                (frame(kind, RENAME, NEWMODE="", NEWOID="", **ok), kw),
                (frame(kind, RENAME, OLDMODE="", OLDOID="", **ok), kw),
                (frame(kind, RENAME, **ok), {**kw, "old_path": "new.txt", "path": "new.txt"}),
                (frame(kind, RENAME, **ok), {**kw, "old_path": ""}),
                (frame(kind, RENAME, **ok), {**kw, "old_path": None}),
                (frame(kind, RENAME + RENAME, **ok), kw),  # two patches
                (frame(kind, RENAME.replace(b"similarity index 90%\n", b""), **ok), kw),
            ]
            for text, args in cases:
                with self.subTest(kind=kind, text=text[:80], args=args):
                    refused(self, kind, text, **args)
            with self.subTest(kind=kind, what="old path without R"):
                refused(self, kind, frame(kind, RENAME, **ok))
                refused(self, kind, frame(kind, RENAME, **ok), change="A", old_path="old.txt", path="new.txt")
        for kind in ("unstaged", "net"):
            with self.subTest(kind=kind), self.assertRaises(GitFileDiffError):
                decode(kind, change="R", old_path="old.txt", path="new.txt")
        refused(self, "commit", frame("commit", RENAME, PARENTS="", PARENT="", BASEOID=EMPTY_TREES[40], OLDMODE="", OLDOID="", **ok), **kw)  # root

    def test_change_a_and_d_reject_malformed_frames(self):
        deletion = b"diff --git a/f b/f\ndeleted file mode 100644\nindex bbbbbbb..0000000\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
        new, gone = dict(OLDMODE="", OLDOID=""), dict(NEWMODE="", NEWOID="")
        for kind in ("branch", "commit"):
            cases = [
                ("A", frame(kind, ADDITION)),  # the old side is not empty
                ("A", frame(kind, ADDITION, **gone)),  # the wrong side is empty
                ("D", frame(kind, deletion, **new)),
                ("D", frame(kind, deletion)),
                ("A", frame(kind, PATCH, **new)),  # a modification patch
                ("A", frame(kind, deletion, **new)),  # the opposite patch
                ("D", frame(kind, ADDITION, **gone)),
                ("A", frame(kind, ADDITION.replace(b"100644", b"100755"), **new)),  # patch mode differs from the frame
                ("A", frame(kind, b"", "0", **new)),  # an addition always changes
                ("A", frame(kind, ADDITION, **{**new, "NEWMODE": "120000"})),
                ("A", frame(kind, ADDITION, **{**new, "OLDMODE": "100644"})),
                ("D", frame(kind, deletion, **{**gone, "NEWOID": C})),
                ("A", frame(kind, ADDITION + b"-x\n", **new)),  # a deleted line in an addition
            ]
            for change, text in cases:
                with self.subTest(kind=kind, change=change, text=text[:60]):
                    refused(self, kind, text, change=change)
        for kind in ("staged",):
            with self.subTest(kind=kind), self.assertRaises(GitFileDiffError):
                decode(kind, change="A")
        refused(self, "unstaged", frame("unstaged", ADDITION), change="A")  # against the index it is never a new file
        for value in ("a", "", "AD", 1):
            with self.subTest(value=value), self.assertRaises(GitFileDiffError):
                decode("branch", frame("branch", ADDITION, OLDMODE="", OLDOID=""), change=value)
        refused(self, "commit", frame("commit", ADDITION, PARENTS="", PARENT="", BASEOID=EMPTY_TREES[40], OLDMODE="", OLDOID=""),
                change="A")  # a root commit has its own rule

    def test_a_net_deletion_decodes_with_or_without_an_index_entry(self):
        deletion = b"diff --git a/f b/f\ndeleted file mode 100755\nindex " + B[:7].encode() + b"..0000000\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
        for over in ({}, dict(INDEXMODE="", INDEXOID=""), dict(INDEXOID=E)):  # in the index, staged away, a different staged blob
            with self.subTest(over=over):
                got = decode("net", frame("net", deletion, OLDMODE="100755", **over), change="D", head_oid=A)
                self.assertEqual((got.old_mode, got.old_oid, got.new_mode, got.new_oid, got.head_oid, got.diff.deletions, got.diff.additions),
                                 ("100755", B, None, None, A, 1, 0))  # the HEAD blob, never the index entry
        base = dict(OLDMODE="100755")
        refused(self, "net", frame("net", deletion, INDEXMODE="100644", INDEXOID="", **base), change="D")  # half an entry
        refused(self, "net", frame("net", deletion, INDEXMODE="", INDEXOID=C, **base), change="D")
        refused(self, "net", frame("net", deletion, INDEXMODE="120000", **base), change="D")
        refused(self, "net", frame("net", deletion, **base), change="D", head_oid=B)  # not the pinned HEAD
        refused(self, "net", frame("net", deletion, OLDMODE="100644"), change="D")  # HEAD mode differs from the patch
        refused(self, "net", frame("net", deletion, OLDMODE="120000"), change="D")
        refused(self, "net", frame("net", deletion, OLDOID=C, **base), change="D")  # patch header names another blob
        refused(self, "net", frame("net", ADDITION, **base), change="D")  # the opposite patch
        refused(self, "net", frame("net", PATCH, **base), change="D")
        refused(self, "net", frame("net", b"", "0", **base), change="D")  # a deletion always changes
        refused(self, "net", frame("net", ADDITION, **base), change="A")  # no net addition
        refused(self, "net", frame("net", deletion, INDEXMODE="", INDEXOID="", **base))  # an empty entry needs the classification
        refused(self, "net", frame("net", INDEXMODE="", INDEXOID=""))

    def test_a_net_addition_has_no_old_side_and_says_so(self):
        addition = ADDITION.replace(b"ccccccc", C[:7].encode())
        plain = decode("net", frame("net", addition, OLDMODE="", OLDOID=""), change="A", head_oid=A)
        self.assertEqual((plain.change, plain.old_mode, plain.old_oid, plain.new_mode, plain.new_oid, plain.head_oid, plain.diff.additions),
                         ("A", None, None, None, None, A, 1))  # the index entry is validated, never exposed; the working tree is unknown
        gone = b"diff --git a/f b/f\ndeleted file mode 100644\nindex " + B[:7].encode() + b"..0000000\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
        self.assertEqual(decode("net", frame("net", gone), change="D").change, "D")
        self.assertIsNone(decode("net").change)
        self.assertIsNone(decode("staged").change)
        empty = decode("net", frame("net", b"", "0", OLDMODE="", OLDOID=""), change="A")  # added, then removed from disk
        self.assertEqual((empty.changed, empty.diff, empty.change, empty.old_oid, empty.new_oid), (False, None, "A", None, None))
        exec_ = decode("net", frame("net", addition.replace(b"100644", b"100755"), OLDMODE="", OLDOID=""), change="A")
        self.assertEqual((exec_.new_mode, exec_.changed), (None, True))  # the worktree mode is never reported
        none = dict(OLDMODE="", OLDOID="")
        refused(self, "net", frame("net", addition, **none))  # an empty HEAD side needs the classification
        refused(self, "net", frame("net", addition), change="A")  # a HEAD blob and an addition contradict each other
        refused(self, "net", frame("net", addition, OLDMODE="100644", OLDOID=""), change="A")
        refused(self, "net", frame("net", addition, OLDMODE="", OLDOID=B), change="A")
        refused(self, "net", frame("net", addition, INDEXMODE="", INDEXOID="", **none), change="A")  # an addition has an index entry
        refused(self, "net", frame("net", addition, INDEXMODE="120000", **none), change="A")
        refused(self, "net", frame("net", addition, **none), change="A", head_oid=B)
        refused(self, "net", frame("net", gone, **none), change="A")  # the opposite patch
        refused(self, "net", frame("net", PATCH, **none), change="A")
        refused(self, "net", frame("net", addition + b"-x\n", **none), change="A")
        refused(self, "net", frame("net", addition.replace(b"100644", b"120000"), **none), change="A")
        refused(self, "net", frame("net", b"", "1", **none), change="A")
        refused(self, "net", frame("net", b"", "0"), change="D")  # a deletion is never unchanged
        with self.assertRaises(GitFileDiffError):
            decode("staged", change="A")
        gone = b"diff --git a/f b/f\ndeleted file mode 100644\nindex " + C[:7].encode() + b"..0000000\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
        got = decode("unstaged", frame("unstaged", PATCH), change="A")  # a staged addition edited since: a plain change
        self.assertEqual((got.change, got.old_oid, got.new_oid, got.diff.additions), (None, C, None, 1))
        got = decode("unstaged", frame("unstaged", gone), change="A")  # removed since: a deletion against the index
        self.assertEqual((got.change, got.old_oid, got.new_oid, got.diff.deletions), ("D", C, None, 1))
        empty = decode("unstaged", frame("unstaged", b"", "0"), change="A")
        self.assertEqual((empty.changed, empty.change, empty.diff), (False, None, None))
        refused(self, "unstaged", frame("unstaged", ADDITION), change="A")

    def test_unstaged_change_r_keeps_the_verified_old_path_and_never_a_rename_patch(self):
        gone = b"diff --git a/f b/f\ndeleted file mode 100644\nindex " + C[:7].encode() + b"..0000000\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
        kw = dict(change="R", old_path="old.txt", path="new.txt")
        ok = dict(OLDPATH="old.txt")
        got = decode("unstaged", frame("unstaged", PATCH, **ok), **kw)  # edits since the rename was staged: a plain change
        self.assertEqual((got.change, got.old_path, got.old_oid, got.new_oid, got.diff.additions), (None, "old.txt", C, None, 1))
        got = decode("unstaged", frame("unstaged", gone, **ok), **kw)  # removed since: a deletion against the index
        self.assertEqual((got.change, got.old_path, got.diff.deletions), ("D", "old.txt", 1))
        got = decode("unstaged", frame("unstaged", b"", "0", **ok), **kw)
        self.assertEqual((got.changed, got.change, got.old_path, got.diff), (False, None, "old.txt", None))
        for text, args in ((frame("unstaged", PATCH), kw), (frame("unstaged", PATCH, OLDPATH="x.txt"), kw), (frame("unstaged", PATCH, **ok), {**kw, "old_path": "x.txt"}),
                           (frame("unstaged", RENAME, **ok), kw), (frame("unstaged", ADDITION, **ok), kw), (frame("unstaged", PATCH, **ok), {**kw, "path": "old.txt"}),
                           (frame("unstaged", PATCH, **ok), {**kw, "change": "A"}), (frame("unstaged", PATCH, **ok), {})):
            with self.subTest(text=text[:70], args=args):
                refused(self, "unstaged", text, **args)
        with self.assertRaises(GitFileDiffError):
            decode("net", change="R", old_path="old.txt", path="new.txt")

    def test_net_change_r_is_the_head_original_against_the_worktree(self):
        pure = b"diff --git a/old.txt b/new.txt\nsimilarity index 100%\nrename from old.txt\nrename to new.txt\n"
        kw = dict(change="R", old_path="old.txt", path="new.txt")
        ok = dict(OLDPATH="old.txt")
        got = decode("net", frame("net", RENAME, **ok), **kw)
        self.assertEqual((got.change, got.old_path, got.old_oid, got.new_oid, got.new_mode, got.diff.additions), ("R", "old.txt", B, None, None, 1))
        got = decode("net", frame("net", pure, **ok), **kw)  # pure: the worktree is not hashed, so the similarity decides
        self.assertEqual(got.diff.hunks, ())
        mode = pure.replace(b"similarity", b"old mode 100644\nnew mode 100755\nsimilarity")
        self.assertEqual(decode("net", frame("net", mode, **ok), **kw).diff.hunks, ())
        for text, args in ((frame("net", RENAME), kw), (frame("net", RENAME, OLDPATH="x.txt"), kw), (frame("net", PATCH, **ok), kw),
                           (frame("net", ADDITION, **ok), kw), (frame("net", RENAME.replace(b"similarity index 90%", b"similarity index 100%"), **ok), kw),
                           (frame("net", pure.replace(b"100%", b"90%"), **ok), kw), (frame("net", b"", "0", **ok), kw),
                           (frame("net", RENAME, **ok), {**kw, "old_path": "x.txt"}), (frame("net", RENAME, **ok), {**kw, "change": "A"}),
                           (frame("net", RENAME, OLDMODE="120000", **ok), kw), (frame("net", RENAME + RENAME, **ok), kw)):
            with self.subTest(text=text[:70], args=args):
                refused(self, "net", text, **args)

    def test_the_net_head_blob_is_validated(self):
        for key, value in (("OLDOID", ""), ("OLDOID", "x" * 40), ("OLDOID", "0" * 40), ("OLDOID", B[:39]), ("OLDOID", "b" * 64),
                           ("OLDMODE", ""), ("OLDMODE", "120000"), ("OLDMODE", "160000"), ("OLDMODE", "100666")):
            with self.subTest(key=key, value=value):
                refused(self, "net", frame("net", **{key: value}))
        wide = "b" * 64
        got = decode("net", frame("net", HEADOID="a" * 64, OLDOID=wide, INDEXOID="c" * 64), head_oid="a" * 64)
        self.assertEqual(got.old_oid, wide)
        refused(self, "net", frame("net", HEADOID="a" * 64))  # widths must agree
        refused(self, "unstaged", frame("unstaged").replace("@INDEXMODE", "@OLDMODE 100644\n@OLDOID " + B + "\n@INDEXMODE"))

    def test_only_regular_file_modes_are_accepted(self):
        pairs = (("staged", "NEWMODE"), ("staged", "OLDMODE"), ("unstaged", "INDEXMODE"), ("net", "INDEXMODE"),
                 ("branch", "NEWMODE"), ("branch", "OLDMODE"), ("commit", "OLDMODE"), ("commit", "NEWMODE"))
        for mode in ("120000", "160000", "040000", "100666", "10064", "1006444", "abcdef", ""):
            for kind, key in pairs:
                with self.subTest(mode=mode, kind=kind, key=key):
                    refused(self, kind, frame(kind, **{key: mode}))

    def test_object_ids_are_validated(self):
        pairs = (("staged", "NEWOID"), ("staged", "OLDOID"), ("staged", "HEADOID"), ("unstaged", "HEADOID"), ("unstaged", "INDEXOID"), ("net", "HEADOID"), ("branch", "REFOID"),
                 ("branch", "BASEOID"), ("branch", "NEWOID"), ("commit", "HEADOID"), ("commit", "NEWOID"), ("commit", "OLDOID"))
        for oid in ("", "A" * 40, "g" * 40, "a" * 39, "a" * 41, "a" * 40 + " ", "0" * 40, "0" * 64):
            for kind, key in pairs:
                with self.subTest(oid=oid, kind=kind, key=key):
                    refused(self, kind, frame(kind, **{key: oid}))
        refused(self, "branch", frame("branch", HEADOID="a" * 64))  # mixed widths
        refused(self, "staged", frame("staged", NEWOID="c" * 64))

    def test_branch_reference_is_bound_to_the_request(self):
        for ref in ("other", "feat/x", "refs/heads/topic"):
            with self.subTest(ref=ref):
                refused(self, "branch", None, ref=ref)
        for full in ("topic", "refs/tags/topic", "refs/heads/", "refs/heads/top\nic", "refs/heads/topic ", "refs/heads//topic"):
            with self.subTest(full=full):
                refused(self, "branch", frame("branch", REF=full))
        name = "feat/caf\u00e9 x"
        self.assertEqual(decode("branch", frame("branch", REF=f"refs/heads/{name}"), ref=name).ref, name)
        for bad in ("", "-x", "a\nb", "a\x00b"):
            with self.subTest(bad=bad):
                refused(self, "branch", None, ref=bad)

    def test_the_pinned_head_is_checked_when_given(self):
        for kind in ("staged", "unstaged", "net", "branch", "commit"):
            with self.subTest(kind=kind):
                self.assertEqual(decode(kind, head_oid=A).head_oid, A)
                refused(self, kind, None, head_oid=B)

    def test_arguments_of_another_kind_are_rejected(self):
        for text, kind, kw in ((frame("net"), "unknown", {}), (frame("net"), "net", dict(ref="x")),
                               (frame("staged"), "staged", dict(commit=D)), (frame("net"), "net", dict(parent=1)),
                               (frame("branch"), "branch", {}), (frame("commit"), "commit", {})):
            with self.subTest(kind=kind, kw=kw), self.assertRaises((GitFileDiffError, CommitRequestError)):
                decode_file_diff(text, kind, **kw)

    def test_envelope_deviations(self):
        text = frame("net")
        good = text.split("\n")
        variants = [
            "", text + "\n", text.rstrip("\n"), text.replace("@NETDIFF 1", "@NETDIFF 2"), text.replace("@NETDIFF", "@STAGEDDIFF"),
            text.replace("@DATA", "@DATAX"), text.replace("@END", "@END "), text.replace("\n", "\r\n"), " " + text,
            "\n".join(good[:2] + good[3:]), "\n".join(good[:2] + [good[1]] + good[2:]), "\n".join([good[0], good[2], good[1]] + good[3:]),
            text.replace("@HEADOID", "@HEADOID  ", 1), text.replace("@BYTES", "@BYTES  ", 1), "@NETDIFF 1\n" + "x\n" * 300,
        ]
        for variant in variants:
            with self.subTest(variant=variant[:50]):
                refused(self, "net", variant)
        for value in (None, b"x", 1, ["a"]):
            with self.assertRaises(GitFileDiffError):
                decode_file_diff(value, "net")

    def test_payload_deviations(self):
        enc = base64.b64encode(PATCH).decode()
        cases = {
            "length lies": frame("net", size=len(PATCH) + 1), "length too small": frame("net", size=len(PATCH) - 1),
            "non digits": frame("net", size="x"), "leading zero": frame("net", size="0" + str(len(PATCH))),
            "negative": frame("net", size="-1"), "unpadded": frame("net", data=enc.rstrip("=") + "A"),
            "foreign characters": frame("net", data=enc[:-4] + "$$$$"), "whitespace": frame("net", data=enc + " "),
            "non canonical": frame("net", data=base64.b64encode(b"ab").decode()[:-2] + "B=", size=2),
            "empty data for a change": frame("net", data="", size=0),
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                refused(self, "net", text)

    def test_the_patch_is_parsed_strictly_and_errors_never_leak_input(self):
        secret = b"SECRET-TOKEN-123"
        bad = [PATCH + b"+extra\n", PATCH[:-1], b"@@ -1 +1 @@\n" + secret + b"\n", PATCH + b"\0" + secret + b"\n",
               b"\xff\xfe" + secret + b"\n", b"garbage " + secret + b"\n"]
        for raw in bad:
            with self.subTest(raw=raw[:20]), self.assertRaises(GitFileDiffError) as ctx:
                decode("net", frame("net", raw))
            self.assertNotIn("SECRET", str(ctx.exception))
            self.assertIsNone(ctx.exception.__cause__)
        for kind, kw in (("branch", {"ref": "topic\nSECRET"}), ("commit", {"commit": "SECRET"}), ("net", {"head_oid": "SECRET"})):
            with self.assertRaises(ValueError) as ctx:
                decode_file_diff(frame(kind), kind, **kw)
            self.assertNotIn("SECRET", str(ctx.exception))

    def test_a_submodule_patch_is_refused(self):
        gitlink = b"diff --git a/f b/f\nindex 1111111..2222222 160000\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-Subproject commit " + B.encode() + \
                  b"\n+Subproject commit " + C.encode() + b"\n"
        refused(self, "net", frame("net", gitlink))

    def test_size_caps_apply_to_the_text_and_the_raw_bytes(self):
        self.assertTrue(issubclass(FileDiffTooLarge, GitFileDiffError))
        with self.assertRaises(FileDiffTooLarge):
            decode("net", frame("net", b"x" * 100), max_bytes=99)
        with self.assertRaises(FileDiffTooLarge):  # the text is rejected before any decoding
            decode("net", "@NETDIFF 1\n" + "A" * (4 * MAX_PATCH_BYTES))
        big = b"diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-" + b"x" * (MAX_PATCH_BYTES + 1) + b"\n+y\n"
        with self.assertRaises(FileDiffTooLarge):
            decode("net", frame("net", big), max_bytes=MAX_PATCH_BYTES)
        for bad in (-1, MAX_PATCH_BYTES + 1, "5", True):
            with self.subTest(bad=bad):
                refused(self, "net", None, max_bytes=bad)


@unittest.skipUnless(GIT, "git not installed")
class RealScriptOutputTests(unittest.TestCase):
    setUp = base.UnstagedFileDiffScriptTests.setUp
    write = base.UnstagedFileDiffScriptTests.write
    track = base.UnstagedFileDiffScriptTests.track

    def run_script(self, script, **values):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              limit=MAX_PATCH_BYTES, **values) + script
        return subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)},
                              capture_output=True, text=True, timeout=60)

    def out(self, script, **values):
        r = self.run_script(script, **values)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def head(self):
        return git(self.root, "rev-parse", "HEAD")

    def commit(self, message="c"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", message)
        return self.head()

    def edit(self, n=1):
        self.write("a.txt", LINES.replace("line 10\n", f"version {n}\n"))

    def test_staged_unstaged_and_net_frames(self):
        self.edit()
        got = decode_file_diff(self.out(scripts.UNSTAGED_FILE_DIFF, path="a.txt"), "unstaged", head_oid=self.head())
        self.assertEqual((got.changed, got.diff.additions, got.old_oid, got.new_oid, got.head_oid), (True, 1, git(self.root, "rev-parse", ":a.txt"), None, self.head()))
        git(self.root, "add", "a.txt")
        got = decode_file_diff(self.out(scripts.STAGED_FILE_DIFF, path="a.txt"), "staged", head_oid=self.head())
        self.assertEqual((got.head_oid, got.changed, got.old_oid, got.new_oid), (self.head(), True, git(self.root, "rev-parse", "HEAD:a.txt"), git(self.root, "rev-parse", ":a.txt")))
        got = decode_file_diff(self.out(scripts.NET_FILE_DIFF, path="a.txt"), "net", head_oid=self.head())
        self.assertEqual((got.head_oid, got.diff.deletions), (self.head(), 1))
        self.write("a.txt", LINES)  # undone in the worktree: nets out against HEAD
        got = decode_file_diff(self.out(scripts.NET_FILE_DIFF, path="a.txt"), "net")
        self.assertEqual((got.changed, got.diff, got.old_oid, got.new_oid), (False, None, git(self.root, "rev-parse", "HEAD:a.txt"), None))

    def test_binary_and_mode_only_frames(self):
        self.track("img.bin", b"\0\1old")
        self.write("img.bin", b"\0\1new")
        got = decode_file_diff(self.out(scripts.NET_FILE_DIFF, path="img.bin"), "net")
        self.assertEqual((got.diff.binary, got.diff.additions), (True, None))
        git(self.root, "update-index", "--chmod=+x", "a.txt")
        got = decode_file_diff(self.out(scripts.STAGED_FILE_DIFF, path="a.txt"), "staged")
        self.assertEqual((got.diff.hunks, got.old_mode, got.new_mode), ((), "100644", "100755"))

    def test_branch_frames_changed_and_unchanged(self):
        git(self.root, "branch", "topic")
        self.edit()
        head = self.commit()
        got = decode_file_diff(self.out(scripts.BRANCH_FILE_DIFF, ref="topic", path="a.txt"), "branch", ref="topic", head_oid=head)
        self.assertEqual((got.ref, got.head_oid, got.changed, got.diff.additions), ("topic", head, True, 1))
        self.write("o.txt", "x\n")
        self.commit()
        text = self.out(scripts.BRANCH_FILE_DIFF, ref="topic", path="a.txt")
        self.assertTrue(decode_file_diff(text, "branch", ref="topic").changed)
        refused(self, "branch", text, ref="other")

    def test_commit_frames_for_each_parent_and_unchanged(self):
        git(self.root, "switch", "-q", "-c", "side")
        self.write("a.txt", LINES.replace("line 2\n", "side two\n"))
        side = self.commit("side")
        git(self.root, "switch", "-q", "main")
        self.edit()
        main = self.commit("main")
        git(self.root, "merge", "-q", "--no-ff", "--no-edit", "side")
        merge = self.head()
        got = decode_file_diff(self.out(scripts.COMMIT_FILE_DIFF, commit=merge, parent="", path="a.txt"), "commit", commit=merge, head_oid=merge)
        self.assertEqual((got.parent, got.base_oid, got.diff.additions), (1, main, 1))
        got = decode_file_diff(self.out(scripts.COMMIT_FILE_DIFF, commit=merge, parent="2", path="a.txt"), "commit", commit=merge, parent=2)
        self.assertEqual((got.parent, got.base_oid), (2, side))
        self.write("o.txt", "x\n")
        later = self.commit()
        text = self.out(scripts.COMMIT_FILE_DIFF, commit=later, parent="", path="a.txt")
        got = decode_file_diff(text, "commit", commit=later)
        self.assertEqual((got.changed, got.diff), (False, None))
        refused(self, "commit", text, commit=merge)  # the answer to another request
        refused(self, "commit", text, commit=later, parent=2)

    def test_third_parent_of_an_octopus_merge(self):
        self.write("m.txt", "m\n")
        self.commit("main moves")
        for name in ("one", "two", "three"):
            git(self.root, "switch", "-q", "-c", name, "main")
            self.write(f"{name}.txt", name + "\n")
            self.commit(name)
        git(self.root, "switch", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "--no-edit", "one", "two", "three")
        merge = self.head()
        parents = git(self.root, "rev-list", "--parents", "-n", "1", merge).split()[1:]
        self.assertEqual(len(parents), 4)
        got = decode_file_diff(self.out(scripts.COMMIT_FILE_DIFF, commit=merge, parent="3", path="two.txt"), "commit", commit=merge, parent=3)
        self.assertEqual((got.parent, got.base_oid, got.changed), (3, parents[2], False))  # two.txt came from that parent

    def test_root_commit_addition_and_root_symlink(self):
        git(self.root, "switch", "-q", "--orphan", "fresh")
        self.write("n.txt", "one\n")
        os.symlink("n.txt", self.root / "link")
        root = self.commit("root")
        got = decode_file_diff(self.out(scripts.COMMIT_FILE_DIFF, commit=root, parent="", path="n.txt"), "commit", commit=root)
        self.assertEqual((got.parent, got.old_oid, got.old_mode, got.new_mode, got.base_oid, got.diff.additions),
                         (None, None, None, "100644", EMPTY_TREES[40], 1))
        self.assertEqual(self.run_script(scripts.COMMIT_FILE_DIFF, commit=root, parent="", path="link").returncode, 23)

    def test_exit_22_is_the_same_for_a_bad_path_and_a_bad_selector(self):
        self.edit()
        commit = self.commit()
        bad_path = self.run_script(scripts.COMMIT_FILE_DIFF, commit=commit, parent="1", path="../a.txt")
        bad_selector = self.run_script(scripts.COMMIT_FILE_DIFF, commit=commit, parent="9", path="a.txt")
        # the script cannot tell them apart: the future service must validate the path and the selector itself before running it
        self.assertEqual((bad_path.returncode, bad_path.stdout, bad_selector.returncode, bad_selector.stdout), (22, "", 22, ""))


if __name__ == "__main__":
    unittest.main()


class StagedCompareFrameTests(unittest.TestCase):
    def frame(self, head=A, fp=B, raw=b"", **over):
        lines = ["@STAGEDCOMPARE 1", f"@HEADOID {head}", f"@INDEXFP {fp}", f"@BYTES {len(raw)}", "@DATA",
                 base64.b64encode(raw).decode(), "@END", ""]
        return "\n".join(lines)

    def test_a_digest_of_the_index_has_the_object_id_shape_and_width(self):
        self.assertEqual(decode_staged_compare(self.frame(), 1000), (A, B, b""))
        self.assertEqual(decode_staged_compare(self.frame("a" * 64, "b" * 64, b"x"), 1000), ("a" * 64, "b" * 64, b"x"))

    def test_malformed_frames_are_refused(self):
        for text in (self.frame(fp="b" * 64), self.frame(fp="B" * 40), self.frame(fp="0" * 40), self.frame(fp="xyz"),
                     self.frame(head="a" * 64), self.frame().replace("@END\n", ""), self.frame(raw=b"abc", ).replace("@BYTES 3", "@BYTES 2"),
                     self.frame().replace("@INDEXFP", "@INDEX"), self.frame(raw=b"x" * 50)):
            with self.subTest(text=text[:50]), self.assertRaises(GitFileDiffError):
                decode_staged_compare(text, 10)
