"""Pure decoder of the Git commit detail wire format (see `COMMIT_DIFF` in `git_project_scripts.py`).

`commit_request` validates the caller's arguments (full commit id, optional 1-based parent index) before any backend is
contacted. `decode_commit` checks the thirteen-line envelope, the commit metadata (one `HISTORY` record, parsed by
`parse_history`) and the diff (parsed by `parse_compare`, with the optional `hide(path)` callback applied before the totals,
so a protected path or rename origin is dropped and `partial` becomes true). It verifies that the answer is the one asked for:
same commit, selected parent equal to the request (default 1 for a commit with parents), the `@PARENTS` line equal to the
parents in the metadata, `@BASEOID` equal to the selected parent, or to the empty tree of the repository's hash width for a
root commit, which has no selector. Strict: any deviation raises `GitCommitError`, whose message is fixed text and never
contains input. The diff holds paths, modes and counts, never file content, a patch, a body or an email.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from typing import Callable

from src.service.git_compare import CompareHeader, CompareTooLarge, GitCompare, GitCompareError, parse_compare
from src.service.git_history import (GitHistoryError, HistoryCommit, HistoryHeader, history_head_valid, parse_history,
                                     unpack_history_scope)
from src.service.git_status import _B64, _COUNT, _OID, GitStatusError

MAX_PARENT = 999
MAX_META = 16384
# object id of the empty tree for each hash width
EMPTY_TREES = {40: "4b825dc642cb6eb9a060e54bf8d69288fbee4904",
               64: "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321"}


class GitCommitError(GitStatusError):
    """The commit data is malformed, inconsistent with the request or over a limit."""


class CommitRequestError(ValueError):
    """Invalid commit detail arguments (a caller error, not bad Git data)."""


@dataclass(frozen=True)
class GitCommitDetail:
    commit: HistoryCommit
    head_oid: str | None
    detached: bool
    parent: int | None  # 1-based index of the parent compared against, None for a root commit
    base_oid: str  # that parent, or the empty tree for a root commit
    comparison: GitCompare


def _fail(what: str) -> GitCommitError:
    return GitCommitError(f"invalid git commit data: {what}")


def commit_request(commit: str, parent: int | None = None) -> tuple[str, int | None]:
    """Validated (commit id, parent index or None for the default). Raises `CommitRequestError`."""
    if not isinstance(commit, str) or not _OID.fullmatch(commit):
        raise CommitRequestError("invalid commit")
    if parent is not None and (type(parent) is not int or not 1 <= parent <= MAX_PARENT):
        raise CommitRequestError("invalid parent")
    return commit, parent


def decode_commit(text: str, max_bytes: int, commit: str, parent: int | None = None,
                  hide: Callable[[str], bool] | None = None, max_files: int = 5000, *,
                  history_branch: str = "", history_tip: str = "") -> GitCommitDetail:
    """The detail of `commit` against its `parent` (1-based, default 1) from a `@COMMIT 1` envelope."""
    commit, parent = commit_request(commit, parent)
    if not isinstance(text, str):
        raise _fail("envelope")
    if len(text) > ((max_bytes + 2) // 3) * 4 + ((MAX_META + 2) // 3) * 4 + 4096 + 130 * MAX_PARENT:
        raise _fail("too large")
    try:
        scoped_tip, text = unpack_history_scope(text, history_branch, history_tip)
    except GitHistoryError:
        raise _fail("scope") from None
    if history_branch and (not history_tip or len(scoped_tip) != len(commit)):
        raise _fail("scope")
    lines = text.split("\n")
    if len(lines) != 13 or lines[-1] != "" or lines[0] != "@COMMIT 1" or lines[9] != "@DATA" or lines[11] != "@END":
        raise _fail("envelope")
    values = []
    for index, key in ((1, "HEADOID"), (2, "COMMITOID"), (3, "PARENTS"), (4, "PARENT"), (5, "BASEOID"), (6, "DETACHED"),
                       (7, "META"), (8, "BYTES")):
        prefix = f"@{key} "
        if not lines[index].startswith(prefix) and lines[index] != prefix.rstrip():
            raise _fail("envelope")
        values.append(lines[index][len(prefix):])
    head_oid, commit_oid, parents_text, selected, base_oid, detached, meta_b64, size = values
    width = len(commit)
    if commit_oid != commit:
        raise _fail("commit")
    if not history_head_valid(head_oid, detached, commit, scoped=bool(history_branch)):
        raise _fail("head")
    parents = parents_text.split(" ") if parents_text else []
    if len(parents) > MAX_PARENT or any(len(p) != width or not _OID.fullmatch(p) for p in parents) or len(set(parents)) != len(parents):
        raise _fail("parents")
    if not parents:
        if parent is not None or selected != "" or base_oid != EMPTY_TREES.get(width):
            raise _fail("parent")
        chosen = None
    else:
        if selected == "" or not _COUNT.fullmatch(selected) or selected.startswith("0"):
            raise _fail("parent")
        chosen = int(selected)
        if chosen != (1 if parent is None else parent) or chosen > len(parents) or base_oid != parents[chosen - 1]:
            raise _fail("parent")
    meta = _b64(meta_b64, MAX_META, "metadata")
    try:
        page = parse_history(meta, HistoryHeader(head_oid or None, commit, 0, detached == "1"), 1)
    except GitHistoryError:
        raise _fail("metadata") from None
    if len(page.commits) != 1 or page.more or page.commits[0].oid != commit or list(page.commits[0].parents) != parents:
        raise _fail("metadata")
    if not _COUNT.fullmatch(size) or int(size) > max_bytes:
        raise _fail("length")
    raw = _b64(lines[10], max_bytes, "data", int(size))
    try:
        comparison = parse_compare(raw, CompareHeader("commit", commit, head_oid or None, base_oid, detached == "1"), hide, max_files)
    except CompareTooLarge:
        raise
    except GitCompareError:
        raise _fail("diff") from None
    return GitCommitDetail(page.commits[0], head_oid or None, detached == "1", chosen, base_oid, comparison)


def _b64(data: str, limit: int, what: str, expect: int | None = None) -> bytes:
    if not _B64.fullmatch(data) or len(data) > ((limit + 2) // 3) * 4:
        raise _fail(what)
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise _fail(what) from None
    if base64.b64encode(raw).decode() != data or len(raw) > limit or (expect is not None and len(raw) != expect):
        raise _fail(what)
    return raw
