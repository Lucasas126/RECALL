"""Pure model and strict parser of one-file unified Git text patches.

`parse_file_diff(patch)` takes the raw bytes of the patch of a single file (optional header lines, then hunks) and returns
a `FileDiff` with hunks, ranges and, per line, kind, text and old/new numbers. Anything unexpected raises `GitDiffError`,
whose message is fixed text and never contains input. Header lines are skipped, never interpreted or trusted.
The input stays in `FileDiff.patch` for internal use.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from src.service.git_status import GitStatusError

LineKind = Literal["context", "added", "deleted"]


class GitDiffError(GitStatusError):
    """The patch is malformed; the message never includes input."""


@dataclass(frozen=True)
class DiffLine:
    kind: LineKind
    text: str
    old_no: int | None  # None for added lines
    new_no: int | None  # None for deleted lines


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
    additions: int
    deletions: int
    patch: bytes = field(repr=False, compare=False)


_HUNK = re.compile(r"@@ -([0-9]{1,10})(?:,([0-9]{1,10}))? \+([0-9]{1,10})(?:,([0-9]{1,10}))? @@(?: (.*))?\Z", re.S)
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
    while pos < len(rows) and not rows[pos].startswith("@@"):
        pos += 1
    if pos == len(rows):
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
            lines.append(DiffLine(
                kind, rows[pos][1:], None if kind == "added" else old_no, None if kind == "deleted" else new_no,
            ))
            old_no += kind != "added"
            new_no += kind != "deleted"
            pos += 1
        hunks.append(DiffHunk(old_start, old_count, new_start, new_count, match[5] or "", tuple(lines)))

    added = sum(line.kind == "added" for h in hunks for line in h.lines)
    deleted = sum(line.kind == "deleted" for h in hunks for line in h.lines)
    return FileDiff(tuple(hunks), added, deleted, patch)
