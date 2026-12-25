"""Pure decoder and parser of the Git status wire format (see `STATUS` in `git_project_scripts.py`).

`decode_envelope` checks the five-line envelope and returns the raw `git status --porcelain=v2 -z` bytes, `parse_status`
turns them into a `GitStatus`. Both are strict: any deviation raises `GitStatusError`, whose message is fixed text and
never contains input. Paths are kept exactly as Git printed them (strict UTF-8, no replacement); a path that is not valid
UTF-8, absolute or not normalized is an error, never silently altered. An optional `hide(path)` callback marks protected
paths: an entry whose path or origin path is hidden is dropped and `GitStatus.partial` becomes true, without a count or
any trace of the hidden entry. A caller must never present a partial status as a clean tree.
"""
from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from typing import Callable

MAX_ENTRIES = 5000


class GitStatusError(ValueError):
    """The status data is malformed, truncated, over a limit or could not be filtered."""


class StatusTooLarge(GitStatusError):
    """The status holds more entries than allowed: a size limit, not malformed data."""


@dataclass(frozen=True)
class StatusEntry:
    path: str
    kind: str  # changed, renamed, copied, untracked, conflict
    staged: str | None = None  # modified, typechange, added, deleted, renamed, copied
    unstaged: str | None = None
    orig_path: str | None = None  # source of a rename or copy
    is_dir: bool = False  # untracked directory: one entry, not one per file
    conflict: str | None = None  # the two-letter unmerged code, for example UU


@dataclass(frozen=True)
class GitStatus:
    head: str | None  # branch name, None when detached
    oid: str | None  # None on an unborn branch
    detached: bool
    unborn: bool
    upstream: str | None
    ahead: int | None
    behind: int | None
    entries: tuple[StatusEntry, ...]
    partial: bool  # some entries were omitted by the filter: not a complete picture


_COUNT = re.compile(r"(0|[1-9][0-9]{0,9})")
_B64 = re.compile(r"[A-Za-z0-9+/]*={0,2}")
_OID = re.compile(r"([0-9a-f]{40}|[0-9a-f]{64})")
_MODE = re.compile(r"[0-7]{6}")
_SUB = re.compile(r"N\.\.\.|S[C.][M.][U.]")
_SCORE = re.compile(r"[RC](0|[1-9][0-9]{0,2})")
_AB = re.compile(r"\+(0|[1-9][0-9]*) -(0|[1-9][0-9]*)")
_CONFLICTS = frozenset(("DD", "AU", "UD", "UA", "DU", "AA", "UU"))
_STATE = {"M": "modified", "T": "typechange", "A": "added", "D": "deleted", "R": "renamed", "C": "copied", ".": None}


def _fail(what: str) -> GitStatusError:
    return GitStatusError(f"invalid git status data: {what}")


def decode_envelope(text: str, max_bytes: int) -> bytes:
    """The raw status bytes of a `@STATUS 1` envelope, at most `max_bytes`."""
    if not isinstance(text, str):
        raise _fail("envelope")
    # the base64 line is checked for size before anything is split or decoded
    if len(text) > ((max_bytes + 2) // 3) * 4 + 64:
        raise _fail("too large")
    lines = text.split("\n")
    if len(lines) != 6 or lines[5] != "" or lines[0] != "@STATUS 1" or lines[2] != "@DATA" or lines[4] != "@END":
        raise _fail("envelope")
    if not lines[1].startswith("@BYTES ") or not _COUNT.fullmatch(lines[1][7:]):
        raise _fail("length")
    count = int(lines[1][7:])
    if count > max_bytes:
        raise _fail("too large")
    data = lines[3]
    if len(data) != ((count + 2) // 3) * 4 or not _B64.fullmatch(data):
        raise _fail("data")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise _fail("data") from None
    if len(raw) != count or base64.b64encode(raw).decode() != data:
        raise _fail("data")
    return raw


def _text(raw: bytes) -> str:
    try:
        value = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _fail("encoding") from None
    if not value or "\0" in value:
        raise _fail("empty value")
    return value


def _path(raw: bytes, *, directory: bool = False) -> tuple[str, bool]:
    value = _text(raw)
    is_dir = directory and value.endswith("/")
    if is_dir:
        value = value[:-1]
    parts = value.split("/")
    if value.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise _fail("path")
    return value, is_dir


def _states(xy: str, *, rename: bool) -> tuple[str | None, str | None]:
    if len(xy) != 2 or xy == ".." or any(c not in _STATE for c in xy):
        raise _fail("state")
    if not rename and ("R" in xy or "C" in xy):
        raise _fail("state")
    return _STATE[xy[0]], _STATE[xy[1]]


def _header(raw: bytes) -> tuple[str, str]:
    key, _, value = raw[2:].partition(b" ")
    return _text(key), _text(value)


def parse_status(raw: bytes, hide: Callable[[str], bool] | None = None, max_entries: int = MAX_ENTRIES) -> GitStatus:
    """Parse `git status --porcelain=v2 -z --branch` output; strict, bounded, nothing lossy."""
    if not isinstance(raw, bytes) or not raw.endswith(b"\0"):
        raise _fail("record end")
    tokens = raw[:-1].split(b"\0")
    headers: dict[str, str] = {}
    i = 0
    while i < len(tokens) and tokens[i].startswith(b"# "):
        key, value = _header(tokens[i])
        if key in headers or key not in ("branch.oid", "branch.head", "branch.upstream", "branch.ab"):
            raise _fail("branch header")
        headers[key] = value
        i += 1
    if "branch.oid" not in headers or "branch.head" not in headers:
        raise _fail("branch header")
    unborn = headers["branch.oid"] == "(initial)"
    if not unborn and not _OID.fullmatch(headers["branch.oid"]):
        raise _fail("branch header")
    detached = headers["branch.head"] == "(detached)"
    ahead = behind = None
    if "branch.ab" in headers:
        match = _AB.fullmatch(headers["branch.ab"])
        if not match or "branch.upstream" not in headers:
            raise _fail("branch header")
        ahead, behind = int(match[1]), int(match[2])

    entries: list[StatusEntry] = []
    seen = 0
    partial = False

    def keep(*paths: str | None) -> bool:
        if hide is None:
            return True
        try:
            return not any(hide(p) for p in paths if p is not None)
        except Exception:
            raise _fail("filter") from None

    while i < len(tokens):
        token = tokens[i]
        i += 1
        seen += 1
        if seen > max_entries:
            raise StatusTooLarge("git status has too many entries")
        kind = token[:2]
        entry: StatusEntry
        if kind == b"? ":
            path, is_dir = _path(token[2:], directory=True)
            entry = StatusEntry(path, "untracked", is_dir=is_dir)
        elif kind in (b"1 ", b"2 ", b"u "):
            fields = token.split(b" ", {b"1 ": 8, b"2 ": 9, b"u ": 10}[kind])
            if len(fields) != {b"1 ": 9, b"2 ": 10, b"u ": 11}[kind]:
                raise _fail("record")
            try:
                xy = fields[1].decode("ascii")
                sub = fields[2].decode("ascii")
                rest = [f.decode("ascii") for f in fields[3:-1]]
            except UnicodeDecodeError:
                raise _fail("record") from None
            if not _SUB.fullmatch(sub):
                raise _fail("record")
            if kind == b"u ":
                if xy not in _CONFLICTS or not all(_MODE.fullmatch(m) for m in rest[:4]) \
                        or not all(_OID.fullmatch(o) for o in rest[4:]):
                    raise _fail("record")
                path, _ = _path(fields[-1])
                entry = StatusEntry(path, "conflict", conflict=xy)
            else:
                if not all(_MODE.fullmatch(m) for m in rest[:3]) or not all(_OID.fullmatch(o) for o in rest[3:5]):
                    raise _fail("record")
                if kind == b"1 ":
                    if len(rest) != 5:
                        raise _fail("record")
                    staged, unstaged = _states(xy, rename=False)
                    path, _ = _path(fields[-1])
                    entry = StatusEntry(path, "changed", staged, unstaged)
                else:
                    score = rest[5]
                    if len(rest) != 6 or not _SCORE.fullmatch(score) or score[0] not in xy:
                        raise _fail("record")
                    staged, unstaged = _states(xy, rename=True)
                    path, _ = _path(fields[-1])
                    if i >= len(tokens):
                        raise _fail("record")
                    orig, _ = _path(tokens[i])
                    i += 1
                    entry = StatusEntry(path, "renamed" if score[0] == "R" else "copied", staged, unstaged, orig_path=orig)
        else:
            raise _fail("record")
        if keep(entry.path, entry.orig_path):
            entries.append(entry)
        else:
            partial = True
    return GitStatus(None if detached else headers["branch.head"], None if unborn else headers["branch.oid"], detached,
                     unborn, headers.get("branch.upstream"), ahead, behind, tuple(entries), partial)
