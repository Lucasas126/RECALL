"""Pure decoder of the Git branch comparison wire format (see `COMPARE_DIFF` in `git_project_scripts.py`).

`decode_compare` checks the ten-line envelope (reference, three object ids of equal width, detached flag, size, one base64
line) and returns the header and the raw `git diff-tree -z --raw --numstat` bytes; `parse_compare` pairs every raw record
with its numstat record by paths (both sides of a rename or copy) and returns normalized file statistics. Both are strict:
any deviation raises `GitCompareError`, whose message is fixed text and never contains input. Paths are kept exactly as Git
printed them (strict UTF-8, no replacement, no absolute or non-normalized path). An optional `hide(path)` callback marks
protected paths: a file whose path or origin path is hidden is dropped before the totals are computed and `partial` becomes
true, with no count or trace of what was hidden. A caller must never present a partial comparison as complete.
Git may read blobs to count lines; no file content is ever returned. Submodule entries (mode 160000) carry no line counts.
"""
from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from typing import Callable

from src.service.git_status import _B64, _COUNT, _MODE, _OID, GitStatusError, _path, _text

MAX_FILES = 5000


class GitCompareError(GitStatusError):
    """The comparison data is malformed, truncated, over a limit or could not be filtered."""


class CompareTooLarge(GitCompareError):
    """More files than allowed: a size limit, not malformed data."""


@dataclass(frozen=True)
class CompareHeader:
    ref: str  # branch name without `refs/heads/`
    ref_oid: str
    head_oid: str | None
    base_oid: str  # the unique merge base the files are compared from
    detached: bool


@dataclass(frozen=True)
class CompareFile:
    path: str
    status: str  # added, deleted, modified, typechange, renamed, copied
    old_path: str | None  # source of a rename or copy
    old_mode: str | None  # six octal digits, None when the file did not exist
    new_mode: str | None
    additions: int | None  # None for binary files and submodules
    deletions: int | None
    binary: bool
    submodule: bool  # a gitlink on either side: no counts
    mode_only: bool  # same content, different mode


@dataclass(frozen=True)
class CompareTotals:
    files: int
    additions: int  # of the visible files; binary files and submodules add nothing
    deletions: int
    binary: int


@dataclass(frozen=True)
class GitCompare:
    header: CompareHeader
    files: tuple[CompareFile, ...]
    totals: CompareTotals
    partial: bool  # some files were omitted by the filter: not a complete picture


_HEADS = "refs/heads/"
_ZERO = re.compile(r"0+")
_SCORE = re.compile(r"[RC][0-9]{3}")
_STATUS = {"A": "added", "D": "deleted", "M": "modified", "T": "typechange", "R": "renamed", "C": "copied"}
_LINES = 11  # ten lines, the last one empty after the final LF


def _fail(what: str) -> GitCompareError:
    return GitCompareError(f"invalid git comparison data: {what}")


def _wrapped(fn, raw: bytes, **kw):
    try:
        return fn(raw, **kw)
    except GitCompareError:
        raise
    except GitStatusError:
        raise _fail("path") from None


def decode_compare(text: str, max_bytes: int, ref: str | None = None) -> tuple[CompareHeader, bytes]:
    """The header and raw bytes (at most `max_bytes`) of a `@COMPARE 1` envelope; `ref` is the branch that was asked for."""
    if not isinstance(text, str):
        raise _fail("envelope")
    if len(text) > ((max_bytes + 2) // 3) * 4 + 1024 + 4 * 1024:  # base64 line plus ids and a bounded reference line
        raise _fail("too large")
    lines = text.split("\n")
    if len(lines) != _LINES or lines[-1] != "" or lines[0] != "@COMPARE 1" or lines[7] != "@DATA" or lines[9] != "@END":
        raise _fail("envelope")
    values = []
    for index, key in ((1, "REF"), (2, "REFOID"), (3, "HEADOID"), (4, "BASEOID"), (5, "DETACHED"), (6, "BYTES")):
        prefix = f"@{key} "
        if not lines[index].startswith(prefix):
            raise _fail("envelope")
        values.append(lines[index][len(prefix):])
    full, ref_oid, head_oid, base_oid, detached, size = values
    if not full.startswith(_HEADS) or len(full) == len(_HEADS) or any(ord(c) < 32 or ord(c) == 127 for c in full):
        raise _fail("reference")
    name = full[len(_HEADS):]
    if ref is not None and name != ref:
        raise _fail("reference")
    oids = (ref_oid, head_oid, base_oid)
    if not all(_OID.fullmatch(o) for o in oids) or len({len(o) for o in oids}) != 1 or _ZERO.fullmatch(base_oid):
        raise _fail("object id")
    if detached not in ("0", "1"):
        raise _fail("detached")
    if not _COUNT.fullmatch(size):
        raise _fail("length")
    count = int(size)
    if count > max_bytes:
        raise _fail("too large")
    data = lines[8]
    if len(data) != ((count + 2) // 3) * 4 or not _B64.fullmatch(data):
        raise _fail("data")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise _fail("data") from None
    if len(raw) != count or base64.b64encode(raw).decode() != data:
        raise _fail("data")
    return CompareHeader(name, ref_oid, head_oid, base_oid, detached == "1"), raw


def _meta(token: bytes, width: int) -> tuple[str, str, str, str, str]:
    """`:<old mode> <new mode> <old oid> <new oid> <status>` as (old mode, new mode, old oid, new oid, status)."""
    try:
        text = token.decode("ascii")
    except UnicodeDecodeError:
        raise _fail("record") from None
    parts = text[1:].split(" ")
    if len(parts) != 5:
        raise _fail("record")
    old_mode, new_mode, old_oid, new_oid, status = parts
    if not (_MODE.fullmatch(old_mode) and _MODE.fullmatch(new_mode)):
        raise _fail("mode")
    if not all(_OID.fullmatch(o) and len(o) == width for o in (old_oid, new_oid)):
        raise _fail("object id")
    return old_mode, new_mode, old_oid, new_oid, status


def _kind(mode: str) -> str:
    return mode[:2]  # 10 regular file, 12 symlink, 16 gitlink


def parse_compare(raw: bytes, header: CompareHeader, hide: Callable[[str], bool] | None = None,
                  max_files: int = MAX_FILES) -> GitCompare:
    """Parse the raw bytes of `decode_compare`; strict, bounded, nothing lossy."""
    if not isinstance(raw, bytes):
        raise _fail("data")
    tokens = raw.split(b"\0")
    if tokens.pop() != b"":
        raise _fail("terminator")
    width = len(header.base_oid)
    records, i = [], 0
    while i < len(tokens) and tokens[i].startswith(b":"):
        old_mode, new_mode, old_oid, new_oid, code = _meta(tokens[i], width)
        letter = code[:1]
        if letter not in _STATUS or (letter in "RC" and not _SCORE.fullmatch(code)) or (letter not in "RC" and len(code) != 1):
            raise _fail("status")
        sides = 2 if letter in "RC" else 1
        if i + 1 + sides > len(tokens):
            raise _fail("record")
        if len(records) >= max_files:
            raise CompareTooLarge("git comparison has too many files")
        paths = [_wrapped(_path, t)[0] for t in tokens[i + 1:i + 1 + sides]]
        records.append((old_mode, new_mode, old_oid, new_oid, letter, paths))
        i += 1 + sides
    stats: dict[tuple[str, ...], tuple[int | None, int | None]] = {}
    count = 0
    while i < len(tokens):
        fields = tokens[i].split(b"\t", 2)
        if len(fields) != 3:
            raise _fail("numstat")
        add, delete, rest = fields
        pair = (None, None) if add == b"-" and delete == b"-" else None
        if pair is None:
            if not (_COUNT.fullmatch(add.decode("ascii", "replace")) and _COUNT.fullmatch(delete.decode("ascii", "replace"))):
                raise _fail("numstat")
            pair = (int(add), int(delete))
        if rest == b"":  # rename or copy: the two paths follow as their own records
            if i + 2 >= len(tokens):
                raise _fail("numstat")
            key = tuple(_wrapped(_path, t)[0] for t in tokens[i + 1:i + 3])
            i += 3
        else:
            key = (_wrapped(_path, rest)[0],)
            i += 1
        if key in stats:
            raise _fail("numstat")
        stats[key] = pair
        count += 1
    if count != len(records):
        raise _fail("numstat")

    files, partial = [], False
    for old_mode, new_mode, old_oid, new_oid, letter, paths in records:
        key = tuple(paths)
        if key not in stats:
            raise _fail("numstat")
        added, removed = stats.pop(key)
        zero_old, zero_new = _ZERO.fullmatch(old_mode) is not None, _ZERO.fullmatch(new_mode) is not None
        if letter == "A" and not (zero_old and not zero_new) or letter == "D" and not (zero_new and not zero_old):
            raise _fail("mode")
        if letter in "MRC" and (zero_old or zero_new):
            raise _fail("mode")
        if letter == "T" and (zero_old or zero_new or _kind(old_mode) == _kind(new_mode)):
            raise _fail("mode")
        if letter == "M" and _kind(old_mode) != _kind(new_mode):
            raise _fail("mode")
        submodule = "16" in (_kind(old_mode), _kind(new_mode))
        if submodule:
            added = removed = None
        files.append(CompareFile(
            path=paths[-1], status=_STATUS[letter], old_path=paths[0] if len(paths) == 2 else None,
            old_mode=None if zero_old else old_mode, new_mode=None if zero_new else new_mode, additions=added,
            deletions=removed, binary=added is None and not submodule, submodule=submodule,
            mode_only=letter == "M" and old_oid == new_oid and old_mode != new_mode))
    if stats:
        raise _fail("numstat")

    kept = []
    for f in files:
        try:
            hidden = any(hide(p) for p in (f.path, f.old_path) if p is not None) if hide else False
        except Exception:
            raise _fail("filter") from None
        if hidden:
            partial = True
        else:
            kept.append(f)
    totals = CompareTotals(len(kept), sum(f.additions or 0 for f in kept), sum(f.deletions or 0 for f in kept),
                           sum(f.binary for f in kept))
    return GitCompare(header, tuple(kept), totals, partial)
