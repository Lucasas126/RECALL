"""Pure model and strict parser of one-file unified Git text patches.

`parse_file_diff(patch)` takes the raw bytes of the patch of a single file (optional header lines, then hunks) and returns
a `FileDiff` with hunks, ranges and, per line, kind, text and old/new numbers. Anything unexpected raises `GitDiffError`,
whose message is fixed text and never contains input. Header lines are skipped, never interpreted or trusted.
The input stays in `FileDiff.patch` for internal use; metadata-only results (binary, gitlink) keep no patch and no counts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from src.service.git_status import GitStatusError

LineKind = Literal["context", "added", "deleted"]
LineEnding = Literal["lf", "crlf", "none"]


class GitDiffError(GitStatusError):
    """The patch is malformed; the message never includes input."""


@dataclass(frozen=True)
class DiffLine:
    kind: LineKind
    text: str
    old_no: int | None  # None for added lines
    new_no: int | None  # None for deleted lines
    ending: LineEnding  # "none": the file ends without a newline there; a CR then stays in `text`


@dataclass(frozen=True)
class DiffHunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    section: str
    lines: tuple[DiffLine, ...]


@dataclass(frozen=True)
class FileDiff:
    hunks: tuple[DiffHunk, ...]
    additions: int | None  # None for metadata-only results, like G03
    deletions: int | None
    binary: bool  # metadata only: no hunks, no counts
    submodule: bool  # a gitlink (mode 160000) on either side: metadata only
    patch: bytes | None = field(repr=False, compare=False)  # None for metadata-only results: no payload is kept


_HUNK = re.compile(r"@@ -([0-9]{1,10})(?:,([0-9]{1,10}))? \+([0-9]{1,10})(?:,([0-9]{1,10}))? @@(?: (.*))?\Z", re.S)
_MAX_HEADER_LINES = 64
_GITLINK = re.compile(r"(?:index [0-9a-f]+\.\.[0-9a-f]+ 160000|(?:old|new|deleted file|new file) mode 160000)\Z")
_BINARY = re.compile(r"Binary files .* differ\Z")
_HEADER_PREFIXES = (
    "diff --git ", "index ", "old mode ", "new mode ", "deleted file mode ", "new file mode ", "similarity index ",
    "dissimilarity index ", "rename from ", "rename to ", "copy from ", "copy to ",
)
_NO_EOL = "\\ No newline at end of file"  # Git's C-locale marker
_KINDS: dict[str, LineKind] = {" ": "context", "+": "added", "-": "deleted"}


def _fail(what: str) -> GitDiffError:
    return GitDiffError(f"invalid git diff: {what}")


def parse_file_diff(patch: bytes) -> FileDiff:
    """Parse the unified patch of one file."""
    try:
        text = patch.decode("utf-8")
    except UnicodeDecodeError:
        raise _fail("not valid UTF-8") from None
    if not text.endswith("\n"):
        raise _fail("missing final newline")
    rows = text.split("\n")[:-1]
    pos = 0
    binary = submodule = seen_files = False
    while pos < len(rows) and not rows[pos].startswith("@@"):
        row = rows[pos]
        if pos >= _MAX_HEADER_LINES:
            raise _fail("header too long")
        if row.startswith("\\"):
            raise _fail("misplaced marker")
        if seen_files:
            raise _fail("unexpected header line")
        if row.startswith("--- "):
            if pos + 1 >= len(rows) or not rows[pos + 1].startswith("+++ "):
                raise _fail("bad file header")
            seen_files = True
            pos += 1
        elif _BINARY.match(row) or row == "GIT binary patch":
            if row == "GIT binary patch":  # the payload is neither parsed nor interpreted
                pos = len(rows)
            elif pos + 1 != len(rows):
                raise _fail("content after binary summary")
            return FileDiff((), None, None, True, submodule, None)
        elif row.startswith("diff --git ") and pos:
            raise _fail("several files")
        elif not row.startswith(_HEADER_PREFIXES):
            raise _fail("unexpected header line")
        elif _GITLINK.match(row):
            submodule = True
        pos += 1
    if pos == len(rows) and not submodule:
        raise _fail("no hunks")

    hunks: list[DiffHunk] = []
    while pos < len(rows):
        match = _HUNK.match(rows[pos])
        if match is None:
            raise _fail("expected a hunk header")
        pos += 1
        old_start, new_start = int(match[1]), int(match[3])
        old_count = 1 if match[2] is None else int(match[2])
        new_count = 1 if match[4] is None else int(match[4])
        old_no = old_start + (not old_count)  # a zero count names the line before the change
        new_no = new_start + (not new_count)
        left_old, left_new = old_count, new_count
        lines: list[DiffLine] = []
        while left_old or left_new:
            if pos >= len(rows):
                raise _fail("truncated hunk")
            kind = _KINDS.get(rows[pos][:1])
            if kind is None:
                raise _fail("bad hunk line")
            left_old -= kind != "added"
            left_new -= kind != "deleted"
            if left_old < 0 or left_new < 0:
                raise _fail("hunk longer than its header")
            content = rows[pos][1:]
            pos += 1
            ending: LineEnding = "lf"
            if pos < len(rows) and rows[pos].startswith("\\"):
                if rows[pos] != _NO_EOL:
                    raise _fail("bad marker")
                ending = "none"
                pos += 1
            elif content.endswith("\r"):
                content, ending = content[:-1], "crlf"
            lines.append(DiffLine(
                kind, content, None if kind == "added" else old_no, None if kind == "deleted" else new_no, ending,
            ))
            old_no += kind != "added"
            new_no += kind != "deleted"
        hunks.append(DiffHunk(old_start, old_count, new_start, new_count, match[5] or "", tuple(lines)))

    added = sum(line.kind == "added" for h in hunks for line in h.lines)
    deleted = sum(line.kind == "deleted" for h in hunks for line in h.lines)
    if submodule:  # hunks only held the commit ids: metadata only
        return FileDiff((), None, None, False, True, None)
    return FileDiff(tuple(hunks), added, deleted, False, False, patch)
